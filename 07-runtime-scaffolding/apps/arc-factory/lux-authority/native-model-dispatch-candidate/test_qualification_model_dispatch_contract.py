"""Synthetic database contract tests; no actual native runtime here."""
import json
import unittest

import qualification_model_dispatch_contract as c
from lux_admission_examiner import native_fingerprint, reviewed_automation_identity
from lux_native_capture_gate import NativeTurn
from lux_native_examiner import EvidenceRefused
from test_lux_native_capture_gate import GateTest

RAW = json.dumps({"output": c.OUTPUT, "exit_code": 0, "error": None})

class TranscriptContractTests(unittest.TestCase):
    def setUp(self):
        f = self.f = GateTest()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.slot = c.reviewed_slot()
        f.args, f.output, f.raw = c.ARGS, c.OUTPUT, RAW
        f.payload = c.reviewed_payload()
        f.identity = reviewed_automation_identity(c.ROUTE, c.CYCLE)
        f.fields.update(seq=1, epoch=1, generation=1, request=f.identity,
                        principal="automation:"+c.ROUTE, target=c.SESSION,
                        payload=f.payload, fingerprint=native_fingerprint(c.SESSION,f.payload,"queue"))
        f.turn = NativeTurn(f.fields["admission_id"],1,c.ROUTE,c.CYCLE,c.SESSION,c.SESSION,1,1,False)
        f.admit()
        from lux_native_capture_gate import capture_terminal
        capture_terminal(f.db, f.slot, f.reserve(call_id=c.CALL_ID), f.raw)
        self.native = f.native_fixture(call_id=c.CALL_ID, origin_id=2)
        self.native.rollback()
        self.native.execute("PRAGMA query_only=OFF")
        for column in ("display_metadata","tool_call_uids","tool_call_uid"):
            self.native.execute("ALTER TABLE messages ADD COLUMN "+column+" TEXT")
        self.native.execute("""INSERT INTO messages(id,session_id,role,content) VALUES(1,?,'user',?)""",
                            (c.SESSION,c.PROMPT))
        self.native.execute("UPDATE messages SET display_metadata=?", (json.dumps(c.META),))
        self.native.execute("UPDATE messages SET tool_call_uids=? WHERE role='assistant'",
                            (json.dumps({c.CALL_ID:"qualification-occurrence-id"}),))
        self.native.execute("UPDATE messages SET tool_call_uid='qualification-occurrence-id' WHERE role='tool'")
        self.native.executescript("CREATE TABLE worker_executions(id INTEGER); CREATE TABLE worker_receipts(id INTEGER);")
        self.native.commit()
        for db in (self.native,f.db):
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")

    def test_exact_snapshot(self):
        proof=c.verify_snapshot(self.native,self.f.db,RAW)
        self.assertEqual(proof["native"]["tool_message_id"],3)
        self.assertEqual(proof["native_tool_occurrence_uid"],"qualification-occurrence-id")

    def test_copied_snapshot_refusals(self):
        c.negative_snapshot_rehearsal(self.native,self.f.db,RAW)

    def test_raw_different_refused(self):
        with self.assertRaises(EvidenceRefused):
            c.verify_snapshot(self.native,self.f.db,RAW+" ")
