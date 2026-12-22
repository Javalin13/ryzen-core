"""Synthetic fixture: no actual native tool or command executed."""
from dataclasses import replace
import unittest

from lux_native_capture_gate import read_capture
from lux_native_dispatch_boundary import DispatchScope, DispatchIds, check_entry, dispatch_once
from lux_native_examiner import EvidenceRefused, sha
import test_lux_native_capture_gate as capture_fixture


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        # Reuse setup/cleanup and synthetic native snapshot fixture, but do not
        # inherit unittest tests (no double-counted capture suite).
        self.fixture = capture_fixture.GateTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.admit()
        self.scope = DispatchScope(self.fixture.turn, "task-from-native", "turn-from-native")
        self.ids = DispatchIds(self.scope.task_id, self.scope.turn_id,
                               self.fixture.slot.target, "call-fixture")
        self.calls = []

    def invoke(self, name, args):
        self.calls.append((name, args.copy()))
        return self.fixture.raw

    def dispatch(self, **kw):
        opts = dict(tool_name="terminal", original_args=self.fixture.args,
                    effective_args=self.fixture.args, invoke_registry=self.invoke)
        return dispatch_once(self.fixture.db, self.fixture.slot,
                             kw.pop("scope", self.scope), kw.pop("ids", self.ids), **(opts | kw))

    def test_exact_native_return_once(self):
        self.assertEqual(self.dispatch(), self.fixture.raw)
        self.assertEqual(self.calls, [("terminal", self.fixture.args)])
        captured = read_capture(self.fixture.db, self.fixture.slot)
        self.assertEqual(captured.result_sha256, sha(self.fixture.raw))
        with self.assertRaises(EvidenceRefused):
            self.dispatch()
        self.assertEqual(len(self.calls), 1)

    def test_bridge_alias_and_nonterminal_entry_denied(self):
        for name in ("tool_call", "connector_batch", "execute_code", "shell", "write_file"):
            with self.subTest(name=name), self.assertRaises(EvidenceRefused):
                check_entry(self.fixture.slot, self.scope, self.ids, tool_name=name, args=self.fixture.args)
        self.assertEqual(self.calls, [])

    def test_middleware_argument_rewrite_denied(self):
        with self.assertRaises(EvidenceRefused):
            self.dispatch(effective_args={"command": self.fixture.args["command"] + "; true"})
        self.assertEqual(self.calls, [])

    def test_unapproved_original_not_laundered_by_middleware(self):
        with self.assertRaises(EvidenceRefused):
            self.dispatch(original_args={"command": "different"}, effective_args=self.fixture.args)
        self.assertEqual(self.calls, [])

    def test_missing_and_wrong_native_ids_denied(self):
        for wrong in (replace(self.ids, task_id="other"), replace(self.ids, turn_id="other"),
                      replace(self.ids, session_id="other"), replace(self.ids, tool_call_id=None)):
            with self.subTest(wrong=wrong), self.assertRaises(EvidenceRefused):
                self.dispatch(ids=wrong)
        self.assertEqual(self.calls, [])

    def test_no_delegated_scope(self):
        wrong = replace(self.scope, turn=replace(self.scope.turn, delegated=True))
        with self.assertRaises(EvidenceRefused):
            self.dispatch(scope=wrong)
        self.assertEqual(self.calls, [])

    def test_registry_exception_consumes_attempt(self):
        def fail(name, args):
            self.calls.append(name)
            raise RuntimeError("fixture")
        with self.assertRaises(RuntimeError):
            self.dispatch(invoke_registry=fail)
        with self.assertRaises(EvidenceRefused):
            self.dispatch()
        self.assertEqual(self.calls, ["terminal"])

    def test_malformed_return_consumes_attempt(self):
        def fail(name, args):
            self.calls.append(name)
            return "not json"
        with self.assertRaises(EvidenceRefused):
            self.dispatch(invoke_registry=fail)
        with self.assertRaises(EvidenceRefused):
            self.dispatch()
        self.assertEqual(self.calls, ["terminal"])

    def test_registry_receives_fresh_exact_argument_map(self):
        def mutate(name, args):
            self.assertIsNot(args, self.fixture.args)
            self.calls.append((name, args.copy()))
            self.assertEqual(args, self.fixture.args)
            return self.fixture.raw
        self.dispatch(invoke_registry=mutate)
        self.assertEqual(self.calls, [("terminal", self.fixture.args)])


