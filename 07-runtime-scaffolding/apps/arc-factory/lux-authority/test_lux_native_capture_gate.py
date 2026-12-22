from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lux_admission_examiner import canonical_digest, native_fingerprint, reviewed_automation_identity
from lux_native_examiner import EvidenceRefused, ReviewedProbe, arguments_sha256, sha
from lux_native_capture_gate import (
    SlotReview, NativeTurn, Ticket, initialize, record_admitted,
    reserve_terminal, capture_terminal, read_capture, correlate_capture,
)


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "scratch.sqlite"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(lambda: self.db.close())
        initialize(self.db)
        self.args = {"command": "printf 'RYZ3N_TEST_001\\n'"}
        self.output = "RYZ3N_TEST_001"
        self.raw = json.dumps({"output": self.output, "exit_code": 0, "error": None})
        self.source = {"fixture": "telegram"}
        self.provenance = {"fixture": "native"}
        self.slot = SlotReview("a" * 64, 0, "route:fixture", "mission-" + "b" * 32,
            "session-fixture", 14, 94, sha("approved prompt"),
            canonical_digest(self.source), canonical_digest(self.provenance),
            ReviewedProbe(self.output, sha(self.args["command"]), arguments_sha256(self.args), self.output))
        self.identity = reviewed_automation_identity(self.slot.route, self.slot.cycle)
        self.payload = {"text": "approved prompt", "native_text_v1": {
            "source": self.source, "route": self.slot.route, "timestamp": "1970-01-01T00:00:00+00:00",
            "event": {"message_id": self.identity}, "provenance": self.provenance,
            "automation": {"identity": self.identity, "owner": self.slot.target}}}
        self.fields = dict(admission_id="c" * 32, seq=19, epoch=14, generation=94,
            created=True, request=self.identity, principal="automation:" + self.slot.route,
            target=self.slot.target, intent="queue", payload=self.payload,
            fingerprint=native_fingerprint(self.slot.target, self.payload, "queue"))
        self.turn = NativeTurn("c" * 32, 19, self.slot.route, self.slot.cycle,
            self.slot.target, self.slot.target, 14, 94, False)

    def admit(self, **kw):
        return record_admitted(self.db, self.slot, **(self.fields | kw))

    def reserve(self, **kw):
        options = {"tool_name": "terminal", "args": self.args, "call_id": "call-fixture"} | kw
        return reserve_terminal(self.db, self.slot, self.turn, **options)

    def test_complete_reopen(self):
        admitted = self.admit()
        ticket = self.reserve()
        result = capture_terminal(self.db, self.slot, ticket, self.raw)
        self.assertEqual(result.admission, admitted)
        self.assertEqual(result.result_sha256, sha(self.raw))
        self.db.close()
        self.db = sqlite3.connect(self.path)
        self.assertEqual(read_capture(self.db, self.slot), result)
        with self.assertRaises(EvidenceRefused):
            self.reserve()

    def test_no_admission_no_tool(self):
        with self.assertRaises(EvidenceRefused):
            self.reserve()

    def test_existing_replay_refused(self):
        with self.assertRaises(EvidenceRefused):
            self.admit(created=False)

    def test_duplicate_admission_refused(self):
        self.admit()
        with self.assertRaises(EvidenceRefused):
            self.admit()

    def test_wrong_epoch_generation(self):
        for kw in ({"epoch": 15}, {"generation": 95}, {"epoch": True}):
            with self.subTest(kw=kw), self.assertRaises(EvidenceRefused):
                self.admit(**kw)

    def test_wrong_native_identity_principal_target_intent(self):
        for kw in ({"request": "wrong"}, {"principal": "wrong"}, {"target": "wrong"},
                   {"intent": "steer"}):
            with self.subTest(kw=kw), self.assertRaises(EvidenceRefused):
                self.admit(**kw)

    def test_wrong_digest_refused(self):
        with self.assertRaises(EvidenceRefused):
            self.admit(fingerprint="0" * 64)

    def test_mutated_prompt_even_with_recomputed_fingerprint(self):
        changed = self.payload | {"text": "different"}
        with self.assertRaises(EvidenceRefused):
            self.admit(payload=changed, fingerprint=native_fingerprint(self.slot.target, changed, "queue"))

    def test_mutated_envelope_even_with_recomputed_fingerprint(self):
        for updates in ({"source": {"fixture": "wrong"}}, {"timestamp": "today"},
                        {"automation": {"identity": self.identity, "owner": "wrong"}}):
            changed = self.payload | {"native_text_v1": self.payload["native_text_v1"] | updates}
            with self.subTest(updates=updates), self.assertRaises(EvidenceRefused):
                self.admit(payload=changed, fingerprint=native_fingerprint(self.slot.target, changed, "queue"))

    def test_nonterminal_and_alternate_args_refused(self):
        self.admit()
        for kw in ({"tool_name": "execute_code"}, {"tool_name": "write_file"},
                   {"args": {"command": self.args["command"] + "; true"}},
                   {"args": self.args | {"background": True}},
                   {"args": self.args | {"workdir": "/tmp"}},
                   {"args": self.args | {"timeout": 1}}):
            with self.subTest(kw=kw), self.assertRaises(EvidenceRefused):
                self.reserve(**kw)
        self.reserve()

    def test_turn_context_mismatch_refused(self):
        self.admit()
        for change in ({"admission_id": "d" * 32}, {"seq": 20}, {"route": "wrong"},
                       {"cycle": "wrong"}, {"session": "child"}, {"delegated": True},
                       {"epoch": 15}, {"generation": 95}):
            with self.subTest(change=change), self.assertRaises(EvidenceRefused):
                reserve_terminal(self.db, self.slot, replace(self.turn, **change),
                    tool_name="terminal", args=self.args, call_id="call-fixture")

    def test_reservation_survives_restart_no_retry(self):
        self.admit()
        self.reserve()
        self.db.close()
        self.db = sqlite3.connect(self.path)
        with self.assertRaises(EvidenceRefused):
            self.reserve(call_id="call-next")
        with self.assertRaises(EvidenceRefused):
            read_capture(self.db, self.slot)

    def test_nonzero_and_wrong_output_refused(self):
        for result in ({"output": self.output, "exit_code": 1, "error": None},
                       {"output": "fake", "exit_code": 0, "error": None},
                       {"output": self.output, "exit_code": False, "error": None},
                       {"output": self.output, "exit_code": 0, "error": "failure"},
                       {"output": self.output, "exit_code": None, "error": None, "status": "yielded"}):
            with self.subTest(result=result):
                fixture = sqlite3.connect(":memory:")
                self.addCleanup(fixture.close)
                initialize(fixture)
                record_admitted(fixture, self.slot, **self.fields)
                ticket = reserve_terminal(fixture, self.slot, self.turn,
                    tool_name="terminal", args=self.args, call_id="call-fixture")
                with self.assertRaises(EvidenceRefused):
                    capture_terminal(fixture, self.slot, ticket, json.dumps(result))
                with self.assertRaises(EvidenceRefused):
                    capture_terminal(fixture, self.slot, ticket, self.raw)
                self.assertEqual(fixture.execute("SELECT phase FROM native_capture").fetchone(),
                                 ("refused",))
                with self.assertRaises(EvidenceRefused):
                    read_capture(fixture, self.slot)

    def test_malformed_result_consumed(self):
        self.admit()
        ticket = self.reserve()
        with self.assertRaises(EvidenceRefused):
            capture_terminal(self.db, self.slot, ticket, "not json")
        with self.assertRaises(EvidenceRefused):
            capture_terminal(self.db, self.slot, ticket, self.raw)

    def test_ticket_nonce_not_stored(self):
        self.admit()
        ticket = self.reserve()
        stored = self.db.execute("SELECT ticket_sha256 FROM native_capture").fetchone()[0]
        self.assertEqual(stored, sha(ticket.nonce))
        self.assertNotEqual(stored, ticket.nonce)

    def test_wrong_ticket_refused(self):
        self.admit()
        ticket = self.reserve()
        for wrong in (Ticket(ticket.binding, "other", ticket.nonce),
                      Ticket("0" * 64, ticket.call_id, ticket.nonce),
                      Ticket(ticket.binding, ticket.call_id, "0" * 64)):
            with self.assertRaises(EvidenceRefused):
                capture_terminal(self.db, self.slot, wrong, self.raw)

    def test_capture_is_not_repeatable(self):
        self.admit()
        ticket = self.reserve()
        capture_terminal(self.db, self.slot, ticket, self.raw)
        with self.assertRaises(EvidenceRefused):
            capture_terminal(self.db, self.slot, ticket, self.raw)

    def test_changed_review_refused(self):
        self.admit()
        changed = replace(self.slot, prompt_sha256=sha("changed"))
        with self.assertRaises(EvidenceRefused):
            reserve_terminal(self.db, changed, self.turn,
                tool_name="terminal", args=self.args, call_id="call-fixture")

    def native_fixture(self, *, result=None, call_id="call-fixture", outcome="completed", child=False):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE session_admissions(seq INTEGER,admission_id TEXT,request_id TEXT,
                principal_id TEXT,target_session_id TEXT,lineage_json TEXT,payload_json TEXT,
                payload_digest TEXT,intent TEXT,status TEXT,outcome TEXT,owner_epoch INTEGER,generation INTEGER);
            CREATE TABLE sessions(id TEXT,parent_session_id TEXT);
            CREATE TABLE messages(id INTEGER,session_id TEXT,role TEXT,tool_call_id TEXT,
                tool_name TEXT,content TEXT,tool_calls TEXT);
        """)
        db.execute("INSERT INTO session_admissions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            self.fields["seq"], self.fields["admission_id"], self.identity, self.fields["principal"],
            self.slot.target, json.dumps([self.slot.target]), json.dumps(self.payload), self.fields["fingerprint"],
            "queue", "terminal", outcome, self.slot.epoch, self.slot.generation))
        db.execute("INSERT INTO sessions VALUES(?,NULL)", (self.slot.target,))
        session = self.slot.target
        if child:
            session = "child"
            db.execute("INSERT INTO sessions VALUES(?,?)", (session, self.slot.target))
        call = json.dumps([{"id": call_id,"function": {"name": "terminal", "arguments": self.args}}])
        db.execute("INSERT INTO messages VALUES(1,?,'assistant',NULL,NULL,NULL,?)", (session, call))
        db.execute("INSERT INTO messages VALUES(2,?,'tool',?,'terminal',?,NULL)",
                   (session, call_id, self.raw if result is None else result))
        db.commit()
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        return db

    def completed_capture(self):
        self.admit()
        capture_terminal(self.db, self.slot, self.reserve(), self.raw)
        return read_capture(self.db, self.slot)

    def test_correlate_same_persisted_result(self):
        captured = self.completed_capture()
        evidence = correlate_capture(self.native_fixture(), self.slot, captured)
        self.assertEqual(evidence["tool_result_sha256"], sha(self.raw))
        self.assertEqual(evidence["tool_message_id"], 2)

    def test_semantically_equal_but_different_persisted_bytes_refused(self):
        captured = self.completed_capture()
        reencoded = json.dumps(json.loads(self.raw), separators=(",", ":"))
        self.assertNotEqual(reencoded, self.raw)
        with self.assertRaises(EvidenceRefused):
            correlate_capture(self.native_fixture(result=reencoded), self.slot, captured)

    def test_persisted_call_identity_differs(self):
        captured = self.completed_capture()
        with self.assertRaises(EvidenceRefused):
            correlate_capture(self.native_fixture(call_id="other"), self.slot, captured)

    def test_native_failed_outcome_refused(self):
        captured = self.completed_capture()
        with self.assertRaises(EvidenceRefused):
            correlate_capture(self.native_fixture(outcome="failed"), self.slot, captured)

    def test_native_child_session_refused(self):
        captured = self.completed_capture()
        with self.assertRaises(EvidenceRefused):
            correlate_capture(self.native_fixture(child=True), self.slot, captured)

    def test_second_slot_without_first_capture_refused(self):
        second = replace(self.slot, ordinal=1, cycle="mission-" + "d" * 32)
        identity = reviewed_automation_identity(second.route, second.cycle)
        payload = self.payload | {"native_text_v1": self.payload["native_text_v1"] | {
            "event": {"message_id": identity},
            "automation": {"identity": identity, "owner": second.target}}}
        opts = self.fields | {"admission_id": "d" * 32, "seq": 20,
            "request": identity, "payload": payload,
            "fingerprint": native_fingerprint(second.target, payload, "queue")}
        with self.assertRaises(EvidenceRefused):
            record_admitted(self.db, second, **opts)
        self.admit()
        ticket = self.reserve()
        with self.assertRaises(EvidenceRefused):
            record_admitted(self.db, second, **opts)
        capture_terminal(self.db, self.slot, ticket, self.raw)
        # This tests only receipt of an already committed second admission;
        # upstream signed decision and wake authorization are separate.
        self.assertEqual(record_admitted(self.db, second, **opts).admission_id, "d" * 32)

    def test_open_transaction_refused(self):
        self.db.execute("BEGIN")
        with self.assertRaises(EvidenceRefused):
            self.admit()
        self.db.rollback()


if __name__ == "__main__":
    unittest.main()
