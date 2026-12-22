"""Scratch-file and synthetic runtime-hook tests, not actual Hermes execution."""
from contextlib import contextmanager
from contextvars import copy_context
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

import lux_native_protected_runtime as runtime
from lux_native_capture_gate import initialize, read_capture
from lux_native_examiner import EvidenceRefused
import test_lux_native_capture_gate as capture_fixture


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = capture_fixture.GateTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.native = Path(directory.name) / "native.sqlite3"
        self.capture = Path(directory.name) / "capture.sqlite3"
        source, self.queue_record = self.fixture.phase_fixture("queued")
        source.rollback()
        with sqlite3.connect(self.native) as native:
            source.backup(native)
        with sqlite3.connect(self.capture) as cap:
            initialize(cap)
        self.native.chmod(0o600)
        self.capture.chmod(0o600)
        cfg = runtime.RuntimeConfiguration(self.fixture.slot, self.native, self.capture)
        patcher = patch.object(runtime, "_configuration", None)
        patcher.start()
        self.addCleanup(patcher.stop)
        runtime.configure(cfg)
        self.ids = SimpleNamespace(task_id="actual-task", turn_id="actual-turn",
                                   session_id=self.fixture.slot.target, tool_call_id="actual-call")
        self.kw = vars(self.ids)
        self.calls = 0

    def claim(self):
        runtime.capture_queue(self.queue_record, created=True)
        started, record = self.fixture.phase_fixture("started")
        started.rollback()
        with sqlite3.connect(self.native) as db:
            started.backup(db)
        runtime.capture_claim(record)
        return record

    @contextmanager
    def scope(self):
        with runtime.claimed_turn_scope(self.claim()):
            runtime.protected_gateway_model_route(self.ids.session_id)
            runtime.protected_model_entry(self.ids.session_id)
            runtime.protected_single_batch([object()])
            yield

    def entry(self, **kw):
        runtime.protected_entry("terminal", self.fixture.args, **(self.kw | kw))

    def terminal_entry(self, **kw):
        opts = dict(task_id=self.ids.task_id, session_id=self.ids.session_id, background=False,
                    timeout=None, force=False, workdir=None, pty=False, notify_on_complete=False,
                    watch_patterns=None, host_local=False, completion_output_chars=0,
                    heartbeat=0, persist_on_release=False)
        runtime.protected_terminal_entry(self.fixture.args["command"], **(opts | kw))

    def plan(self, **kw):
        opts = dict(task_id=self.ids.task_id, session_id=self.ids.session_id, auto_background=None,
                    promoted_from_foreground=None, background=False)
        runtime.protected_execution_plan(self.fixture.args["command"], **(opts | kw))

    def foreground(self):
        runtime.protected_foreground_entry(self.fixture.args["command"], task_id=self.ids.task_id,
                                            session_id=self.ids.session_id, metered=True)

    def invoke(self, name, args):
        self.calls += 1
        self.assertEqual((name, args), ("terminal", self.fixture.args))
        self.terminal_entry()
        self.plan()
        self.foreground()
        return self.fixture.raw

    def dispatch(self, callback=None):
        return runtime.protected_registry_dispatch("terminal", self.fixture.args, self.fixture.args,
                                                    self.ids, self.invoke if callback is None else callback)

    def test_exact_native_hook_shape(self):
        with self.scope():
            self.entry()
            self.assertEqual(self.dispatch(), self.fixture.raw)
            with self.assertRaises(EvidenceRefused):
                self.dispatch()
        with sqlite3.connect(self.capture) as db:
            self.assertEqual(read_capture(db, self.fixture.slot).call_id, self.ids.tool_call_id)
        self.assertEqual(self.calls, 1)

    def test_missing_claim_context_refused(self):
        with self.assertRaises(EvidenceRefused):
            self.entry()

    def test_missing_entry_refused(self):
        with self.scope(), self.assertRaises(EvidenceRefused):
            self.dispatch()

    def test_missing_foreground_hook_refused_and_consumed(self):
        with self.scope():
            self.entry()
            with self.assertRaises(EvidenceRefused):
                self.dispatch(lambda name, args: self.fixture.raw)
            with self.assertRaises(EvidenceRefused):
                self.dispatch()

    def test_no_background_promotion(self):
        def promoted(name, args):
            self.terminal_entry()
            self.plan(auto_background="promoted")
        with self.scope():
            self.entry()
            with self.assertRaises(EvidenceRefused):
                self.dispatch(promoted)

    def test_no_internal_host_local(self):
        def host(name, args):
            self.terminal_entry(host_local=True)
        with self.scope():
            self.entry()
            with self.assertRaises(EvidenceRefused):
                self.dispatch(host)

    def test_second_foreground_refused(self):
        def repeat(name, args):
            self.terminal_entry()
            self.plan()
            self.foreground()
            self.foreground()
        with self.scope():
            self.entry()
            with self.assertRaises(EvidenceRefused):
                self.dispatch(repeat)

    def test_thread_without_native_context_refuses(self):
        with self.scope():
            with ThreadPoolExecutor(max_workers=1) as pool:
                with self.assertRaises(EvidenceRefused):
                    pool.submit(self.entry).result()

    def test_wrong_entry_session(self):
        with self.scope(), self.assertRaises(EvidenceRefused):
            self.entry(session_id="other")

    def test_candidate_config_refuses_world_readable_file(self):
        self.capture.chmod(0o644)
        with self.assertRaises(EvidenceRefused):
            runtime.capture_queue(self.queue_record, created=True)

    def test_actual_ingress_ref_matches_claim(self):
        record = self.claim()
        with runtime.claimed_turn_scope(record):
            runtime.protected_ingress_entry(SimpleNamespace(session_id=self.fixture.slot.target), record)
            with self.assertRaises(EvidenceRefused):
                runtime.protected_ingress_entry(SimpleNamespace(session_id="wrong"), record)

    def test_ingress_claim_missing_refused(self):
        with self.assertRaises(EvidenceRefused):
            runtime.protected_ingress_entry(SimpleNamespace(session_id=self.fixture.slot.target), {})

    def test_managed_or_cron_route_refused(self):
        with self.scope(), self.assertRaises(EvidenceRefused):
            runtime.refuse_out_of_process_route()

    def test_nonregistry_tool_refused(self):
        with self.scope(), self.assertRaises(EvidenceRefused):
            runtime.refuse_nonregistry_tool()

    def test_worker_context_copy_preserves_claim_and_dispatch(self):
        with self.scope():
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertEqual(pool.submit(copy_context().run, self.entry).result(), None)
                self.assertEqual(pool.submit(copy_context().run, self.dispatch).result(), self.fixture.raw)
        self.assertEqual(self.calls, 1)

    def test_copied_context_revoked_on_claim_exit(self):
        with self.scope():
            stale = copy_context()
        with self.assertRaisesRegex(EvidenceRefused, "context closed"):
            stale.run(self.entry)

    def test_copied_registry_context_revoked_on_callback_exit(self):
        saved = []
        def callback(name, args):
            self.terminal_entry()
            self.plan()
            self.foreground()
            saved.append(copy_context())
            return self.fixture.raw
        with self.scope():
            self.entry()
            self.dispatch(callback)
            with self.assertRaisesRegex(EvidenceRefused, "context closed"):
                saved[0].run(self.foreground)

    def test_model_requires_direct_route(self):
        with runtime.claimed_turn_scope(self.claim()):
            with self.assertRaises(EvidenceRefused):
                runtime.protected_model_entry(self.ids.session_id)
            with self.assertRaises(EvidenceRefused):
                runtime.protected_gateway_model_route("wrong")
            runtime.protected_gateway_model_route(self.ids.session_id)
            with self.assertRaises(EvidenceRefused):
                runtime.protected_gateway_model_route(self.ids.session_id)
            runtime.protected_model_entry(self.ids.session_id)
            with self.assertRaises(EvidenceRefused):
                runtime.protected_model_entry(self.ids.session_id)

    def test_tool_requires_one_call_batch(self):
        with runtime.claimed_turn_scope(self.claim()):
            with self.assertRaises(EvidenceRefused):
                self.entry()
            runtime.protected_gateway_model_route(self.ids.session_id)
            runtime.protected_model_entry(self.ids.session_id)
            for batch in (None, [], [object(), object()]):
                with self.assertRaises(EvidenceRefused):
                    runtime.protected_single_batch(batch)
            runtime.protected_single_batch([object()])
            with self.assertRaises(EvidenceRefused):
                runtime.protected_single_batch([object()])
            self.entry()

    def test_alternate_workers_and_followup_refused_even_with_claim(self):
        with self.scope():
            for refusal in (runtime.refuse_concurrent_tool_batch, runtime.refuse_followup_turn):
                with self.assertRaises(EvidenceRefused):
                    refusal()
