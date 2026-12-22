"""Synthetic terminal proof tests. No VPS state or actual command execution."""
import json
import sqlite3
import unittest
from dataclasses import replace
from lux_native_examiner import EvidenceRefused, ReviewedProbe, arguments_sha256, sha, verify_terminal

MARKER = "LUX_REVIEW_CALIBRATION_001"
OUTPUT = MARKER + "\nRESULT=PASS\n"
ARGS = {"command": "printf reviewed-fixture", "timeout": 10}
REVIEW = ReviewedProbe(MARKER, sha(ARGS["command"]), arguments_sha256(ARGS), OUTPUT)


class TerminalProofTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE sessions(id TEXT,parent_session_id TEXT);
            CREATE TABLE messages(id INTEGER,session_id TEXT,role TEXT,tool_call_id TEXT,
                tool_name TEXT,content TEXT,tool_calls TEXT);
            INSERT INTO sessions VALUES('admission',NULL),('child','admission'),('other',NULL);
        """)

    def call(self, args=ARGS, sid="child", ident=1, call_id="call_test", raw=None):
        raw = raw if raw is not None else json.dumps(
            [{"id": call_id, "function": {"name": "terminal", "arguments": args}}])
        self.db.execute("INSERT INTO messages VALUES(?,?,'assistant',NULL,NULL,NULL,?)",
                        (ident, sid, raw))
        return raw

    def result(self, output=OUTPUT, sid="child", ident=2, code=0, raw=None):
        raw = raw if raw is not None else json.dumps({"exit_code": code, "output": output})
        self.db.execute("INSERT INTO messages VALUES(?,?,'tool','call_test','terminal',?,NULL)",
                        (ident, sid, raw))
        return raw

    def verify(self, reviewed=REVIEW, target="admission"):
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        self.db.execute("BEGIN")
        return verify_terminal(self.db, target, reviewed)

    def test_exact_native_terminal(self):
        call, result = self.call(), self.result()
        self.assertEqual(self.verify(), {"tool_message_id":2, "tool_call_sha256":sha(call),
            "command_sha256":sha(ARGS["command"]), "tool_result_sha256":sha(result)})

    def test_json_string_arguments(self):
        self.call(json.dumps(ARGS)); self.result()
        self.assertEqual(self.verify()["tool_message_id"], 2)

    def test_changed_arguments(self):
        self.call(ARGS | {"timeout": 60}); self.result()
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_changed_command(self):
        self.call(ARGS | {"command": "unreviewed"}); self.result()
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_extra_output(self):
        self.call(); self.result(OUTPUT+"unreviewed\n")
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_nonzero_and_boolean_exit(self):
        self.call(); self.result(code=True)
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_nonzero_exit(self):
        self.call(); self.result(code=1)
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_duplicate_result(self):
        self.call(); self.result(); self.result(ident=3)
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_duplicate_call(self):
        self.call(ident=0); self.call(); self.result()
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_wrong_session(self):
        self.call(sid="other"); self.result(sid="other")
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_cycle(self):
        self.db.execute("UPDATE sessions SET parent_session_id='child' WHERE id='child'")
        self.call(); self.result()
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_duplicate_json_key(self):
        self.call()
        self.result(raw='{"exit_code":1,"exit_code":0,"output":'+json.dumps(OUTPUT)+'}')
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_wrong_tool_after_result(self):
        self.result(); self.call(ident=3)
        with self.assertRaises(EvidenceRefused): self.verify()

    def test_no_query_only_snapshot(self):
        self.call(); self.result()
        with self.assertRaises(EvidenceRefused): verify_terminal(self.db, "admission", REVIEW)

    def test_wrong_reviewed_output(self):
        with self.assertRaises(EvidenceRefused): replace(REVIEW, output="other")
