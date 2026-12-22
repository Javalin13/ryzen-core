from dataclasses import replace
import json
from enum import Enum
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lux_admission_examiner import canonical_digest, native_fingerprint, reviewed_automation_identity
from lux_native_examiner import EvidenceRefused, ReviewedProbe, arguments_sha256, sha
from lux_native_capture_gate import (
    SlotReview, NativeTurn, Ticket, initialize, record_enqueued, record_claimed,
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

    def phase_fixture(self, phase, fields=None, **changes):
        f = self.fields if fields is None else fields
        f = f | changes
        generation = f.get("queued_generation", 0) if phase == "queued" else f["generation"]
        record = {"seq": f["seq"], "admission_id": f["admission_id"], "request_id": f["request"],
                  "principal_id": f["principal"], "target_session_id": f["target"],
                  "payload": f["payload"], "intent": f["intent"], "status": phase,
                  "outcome": None, "owner_epoch": f["epoch"], "generation": generation}
        native = sqlite3.connect(":memory:")
        self.addCleanup(native.close)
        native.execute("""CREATE TABLE session_admissions(seq INTEGER,admission_id TEXT,request_id TEXT,
                principal_id TEXT,target_session_id TEXT,lineage_json TEXT,payload_json TEXT,
                payload_digest TEXT,intent TEXT,status TEXT,outcome TEXT,owner_epoch INTEGER,generation INTEGER)""")
        native.execute("INSERT INTO session_admissions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",(
            record["seq"], record["admission_id"], record["request_id"], record["principal_id"],
            record["target_session_id"], f.get("lineage_raw", json.dumps([f["target"]])),
            f.get("payload_raw", json.dumps(f["payload"])), f["fingerprint"], record["intent"],
            record["status"], record["outcome"], record["owner_epoch"], record["generation"]))
        native.execute("CREATE TABLE sessions(id TEXT,runtime_generation INTEGER)")
        native.execute("INSERT INTO sessions VALUES(?,?)", (
            f["target"], f.get("runtime_generation", f["generation"] - 1 if phase == "queued" else f["generation"])))
        native.execute("CREATE TABLE messages(id INTEGER)")
        mark = f.get("transcript_mark", 0)
        if f.get("history_max", mark) > 0:
            native.execute("INSERT INTO messages VALUES(?)", (f.get("history_max", mark),))
        if phase == "started":
            record["transcript_mark"] = mark
        native.commit()
        native.execute("PRAGMA query_only=ON")
        native.execute("BEGIN")
        return native, record

    def enqueue(self, db=None, slot=None, **kw):
        fields = self.fields | kw
        native, record = self.phase_fixture("queued", fields)
        record_enqueued(self.db if db is None else db, native,
                        self.slot if slot is None else slot, record=record, created=fields["created"])

    def claim(self, db=None, slot=None, **kw):
        native, record = self.phase_fixture("started", self.fields | kw)
        return record_claimed(self.db if db is None else db, native,
                              self.slot if slot is None else slot, record=record)

    def admit(self, db=None, slot=None, **kw):
        self.enqueue(db, slot, **kw)
        return self.claim(db, slot, **kw)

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

    def test_wrong_epoch(self):
        for kw in ({"epoch": 15}, {"epoch": True}):
            with self.subTest(kw=kw), self.assertRaises(EvidenceRefused):
                self.enqueue(**kw)

    def test_wrong_claimed_generation(self):
        self.enqueue()
        with self.assertRaises(EvidenceRefused):
            self.claim(generation=95)
        with self.assertRaises(EvidenceRefused):
            self.reserve()

    def test_queue_generation_not_execution_stamp(self):
        self.enqueue(queued_generation=0)
        self.assertEqual(self.db.execute("SELECT phase,queued_generation FROM native_capture").fetchone(),
                         ("queued", 0))
        with self.assertRaises(EvidenceRefused):
            self.reserve()
        admitted = self.claim()
        self.assertEqual(admitted.generation, 94)
        self.reserve()

    def test_claim_without_fresh_queued_capture_refused(self):
        with self.assertRaises(EvidenceRefused):
            self.claim()

    def test_queue_record_is_not_claim(self):
        self.enqueue()
        native, record = self.phase_fixture("queued")
        with self.assertRaises(EvidenceRefused):
            record_claimed(self.db, native, self.slot, record=record)

    def test_started_record_is_not_queue(self):
        native, record = self.phase_fixture("started")
        with self.assertRaises(EvidenceRefused):
            record_enqueued(self.db, native, self.slot, record=record, created=True)

    def test_native_return_mismatch_refused(self):
        native, record = self.phase_fixture("queued")
        record["seq"] += 1
        with self.assertRaises(EvidenceRefused):
            record_enqueued(self.db, native, self.slot, record=record, created=True)

    def test_queue_claim_payload_bytes_must_match(self):
        self.enqueue()
        with self.assertRaises(EvidenceRefused):
            self.claim(payload_raw=json.dumps(self.payload, separators=(",", ":")))

    def test_claim_replay_refused(self):
        self.admit()
        with self.assertRaises(EvidenceRefused):
            self.claim()

    def test_claim_identity_differs_from_queue(self):
        self.enqueue()
        with self.assertRaises(EvidenceRefused):
            self.claim(admission_id="e" * 32)

    def test_query_only_required(self):
        native, record = self.phase_fixture("queued")
        native.rollback()
        with self.assertRaises(EvidenceRefused):
            record_enqueued(self.db, native, self.slot, record=record, created=True)

    def test_previous_capture_schema_not_migrated(self):
        old = sqlite3.connect(":memory:")
        self.addCleanup(old.close)
        old.execute("CREATE TABLE native_capture (phase TEXT)")
        with self.assertRaises(EvidenceRefused):
            initialize(old)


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
                self.admit(db=fixture)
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

    def native_fixture(self, *, result=None, call_id="call-fixture", outcome="completed", child=False, payload_raw=None, origin_id=1):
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
            self.slot.target, json.dumps([self.slot.target]),
            json.dumps(self.payload) if payload_raw is None else payload_raw, self.fields["fingerprint"],
            "queue", "terminal", outcome, self.slot.epoch, self.slot.generation))
        db.execute("INSERT INTO sessions VALUES(?,NULL)", (self.slot.target,))
        session = self.slot.target
        if child:
            session = "child"
            db.execute("INSERT INTO sessions VALUES(?,?)", (session, self.slot.target))
        call = json.dumps([{"id": call_id,"function": {"name": "terminal", "arguments": self.args}}])
        db.execute("INSERT INTO messages VALUES(?,?,'assistant',NULL,NULL,NULL,?)", (origin_id, session, call))
        db.execute("INSERT INTO messages VALUES(?,?,'tool',?,'terminal',?,NULL)",
                   (origin_id + 1, session, call_id, self.raw if result is None else result))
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

    def test_closed_native_payload_reserialization_refused(self):
        captured = self.completed_capture()
        changed = json.dumps(self.payload, separators=(",", ":"))
        self.assertNotEqual(changed, json.dumps(self.payload))
        with self.assertRaises(EvidenceRefused):
            correlate_capture(self.native_fixture(payload_raw=changed), self.slot, captured)

    def test_returned_payload_not_allowed_to_claim_stored_digest(self):
        native, record = self.phase_fixture("queued")
        record["payload"] = self.payload | {"text": "different"}
        with self.assertRaises(EvidenceRefused):
            record_enqueued(self.db, native, self.slot, record=record, created=True)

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
            self.enqueue(slot=second, **opts)
        self.admit()
        ticket = self.reserve()
        with self.assertRaises(EvidenceRefused):
            self.enqueue(slot=second, **opts)
        capture_terminal(self.db, self.slot, ticket, self.raw)
        # This tests only receipt of an already committed second admission;
        # upstream signed decision and wake authorization are separate.
        self.assertEqual(self.admit(slot=second, **opts).admission_id, "d" * 32)

    def test_real_native_enum_status_and_intent(self):
        class Intent(str, Enum):
            QUEUE = "queue"
        class Status(str, Enum):
            QUEUED = "queued"
            STARTED = "started"
        queue, returned = self.phase_fixture("queued")
        returned.update(intent=Intent.QUEUE, status=Status.QUEUED)
        record_enqueued(self.db, queue, self.slot, record=returned, created=True)
        started, returned = self.phase_fixture("started")
        returned.update(intent=Intent.QUEUE, status=Status.STARTED)
        record_claimed(self.db, started, self.slot, record=returned)
        self.reserve()

    def test_queue_generation_must_be_next_native_generation(self):
        with self.assertRaises(EvidenceRefused):
            self.enqueue(runtime_generation=92)

    def test_claim_runtime_generation_must_match(self):
        self.enqueue()
        with self.assertRaises(EvidenceRefused):
            self.claim(runtime_generation=95)

    def test_claim_mark_required_and_bounded(self):
        self.enqueue()
        for change in ({"transcript_mark": 5, "history_max": 0},):
            with self.subTest(change=change), self.assertRaises(EvidenceRefused):
                self.claim(**change)
        started, record = self.phase_fixture("started")
        del record["transcript_mark"]
        with self.assertRaises(EvidenceRefused):
            record_claimed(self.db, started, self.slot, record=record)

    def test_claim_transcript_boundary_disallows_old_assistant_call(self):
        self.admit(transcript_mark=1)
        result = capture_terminal(self.db, self.slot, self.reserve(), self.raw)
        self.assertEqual(result.transcript_mark, 1)
        with self.assertRaises(EvidenceRefused):
            correlate_capture(self.native_fixture(origin_id=1), self.slot, result)
        self.assertEqual(correlate_capture(self.native_fixture(origin_id=2), self.slot, result)
                         ["tool_message_id"], 3)

    def test_claim_transcript_boundary_disallows_old_tool_result(self):
        self.admit(transcript_mark=2)
        captured = capture_terminal(self.db, self.slot, self.reserve(), self.raw)
        with self.assertRaises(EvidenceRefused):
            correlate_capture(self.native_fixture(origin_id=1), self.slot, captured)

    def test_open_transaction_refused(self):
        self.db.execute("BEGIN")
        with self.assertRaises(EvidenceRefused):
            self.admit()
        self.db.rollback()


if __name__ == "__main__":
    unittest.main()
