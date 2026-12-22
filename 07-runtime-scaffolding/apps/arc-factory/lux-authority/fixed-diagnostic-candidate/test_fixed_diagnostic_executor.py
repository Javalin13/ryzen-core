"""Fixed-executor scratch contract tests, with mocked child transport."""
from contextlib import closing
from dataclasses import replace
import json
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import lux_fixed_diagnostic_executor as fixed
import lux_native_protected_runtime as runtime
from lux_native_examiner import EvidenceRefused, ReviewedProbe, sha, arguments_sha256
from test_native_claim_fence_candidate import ClaimFenceTests

class FixedExecutorTests(ClaimFenceTests):
    def setUp(self):
        super().setUp()
        self.fixture.args = {"command": fixed.COMMAND}
        self.fixture.output = fixed.OUTPUT
        self.fixture.raw = json.dumps({"output": fixed.OUTPUT, "exit_code": 0, "error": None})
        self.fixture.slot = replace(self.fixture.slot, probe=ReviewedProbe(
            fixed.MARKER, sha(fixed.COMMAND), arguments_sha256(self.fixture.args), fixed.OUTPUT))
        runtime._configuration = runtime.RuntimeConfiguration(
            self.fixture.slot, self.native, self.capture)

    def invoke_fixed(self, name, args):
        return fixed.execute_fixed_diagnostic(name, args, self.ids)

    def test_exact_fixed_child_transport_and_single_use(self):
        completed = SimpleNamespace(returncode=0, stderr=b"", stdout=(fixed.OUTPUT+"\n").encode("ascii"))
        with self.scope(), patch.object(fixed, "_identity_and_source"), patch.object(
                fixed.subprocess, "run", return_value=completed) as process:
            self.entry()
            raw = self.dispatch(self.invoke_fixed)
            self.assertEqual(json.loads(raw), json.loads(self.fixture.raw))
            self.assertEqual(process.call_args.args, (fixed.ARGV,))
            self.assertIs(process.call_args.kwargs["shell"], False)
            self.assertEqual(process.call_args.kwargs["timeout"], 5)
            with self.assertRaises(EvidenceRefused):
                self.dispatch(self.invoke_fixed)
            process.assert_called_once()

    def test_direct_and_altered_callback_refused(self):
        with patch.object(fixed, "_identity_and_source"), patch.object(fixed.subprocess, "run") as process:
            with self.assertRaises(EvidenceRefused):
                self.invoke_fixed("terminal", self.fixture.args)
            with self.assertRaises(EvidenceRefused):
                self.invoke_fixed("terminal", {"command":"not-reviewed"})
            process.assert_not_called()

    def test_bad_child_result_consumes_attempt(self):
        completed = SimpleNamespace(returncode=0, stderr=b"", stdout=b"unexpected")
        with self.scope(), patch.object(fixed, "_identity_and_source"), patch.object(
                fixed.subprocess, "run", return_value=completed) as process:
            self.entry()
            with self.assertRaises(EvidenceRefused):
                self.dispatch(self.invoke_fixed)
            with self.assertRaises(EvidenceRefused):
                self.dispatch(self.invoke_fixed)
            process.assert_called_once()
        with closing(sqlite3.connect(self.capture)) as cap:
            self.assertEqual(cap.execute("SELECT phase FROM native_capture").fetchone(), ("reserved",))

    def test_native_drift_after_reservation_refuses_child(self):
        def mutate(name, args):
            with closing(sqlite3.connect(self.native)) as db:
                db.execute("UPDATE runtime_epoch SET epoch=epoch+1")
                db.commit()
            return self.invoke_fixed(name, args)
        with self.scope(), patch.object(fixed, "_identity_and_source"), patch.object(fixed.subprocess, "run") as process:
            self.entry()
            with self.assertRaises(EvidenceRefused):
                self.dispatch(mutate)
            process.assert_not_called()
        with closing(sqlite3.connect(self.capture)) as cap:
            self.assertEqual(cap.execute("SELECT phase FROM native_capture").fetchone(), ("reserved",))
