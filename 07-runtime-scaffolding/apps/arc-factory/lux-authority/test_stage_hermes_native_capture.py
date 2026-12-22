"""Renderer fixtures reproduce only approved anchor shapes; never run them."""
import hashlib
import pathlib
import tempfile
import unittest

from lux_native_examiner import EvidenceRefused
from stage_hermes_native_capture import PATCHES, stage


FIXTURES = {
    "gateway/session_automation.py": """async def admit_automation():
    def admit():
        replaced[:] = [replaces] if created and replaces is not None else []
""",
    "gateway/session_authority.py": """class Authority:
    def _stamp_claim(self, ref, live, row):
        if row:  # None or False (the head changed under the write) claimed nothing
            with live.event_stream.lock:
                pass
    async def _drain(self, ref):
        if True:
            if True:
                with admission_turn_scope(self, ref, live, row):
                    pass
""",
    "model_tools.py": """def handle_function_call():
    function_args = coerce_tool_args(function_name, function_args)
def _execute_tool():
    def _dispatch(next_args):
        from tools.connectors import dispatch_connector_call, is_connector_name
        if is_connector_name(function_name):
            return dispatch_connector_call(function_name, next_args, ids.tool_call_id, ids.turn_id, ids.task_id)
        return registry.dispatch(function_name, next_args, **dispatch_kwargs)
""",
    "tools/terminal_tool.py": """def terminal_tool():
    from hermes_cli.observability.shared_metrics_loop import record_terminal_backend as _metered
    try:
        auto_bg = getattr(plan, "auto_background_command", None)
    finally:
        pass
def _run_foreground():
    max_retries = 3
""",
}


class StageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name) / "source"
        self.root.mkdir()
        self.dest = self.root.parent / "staged"
        self.pins = {}
        for relative, source in FIXTURES.items():
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.encode())
            self.pins[relative] = hashlib.sha256(source.encode()).hexdigest()

    def stage(self, **kw):
        return stage(self.root, self.dest, pins=self.pins, **kw)

    def test_exact_pinned_staging_does_not_change_live_bytes(self):
        result = self.stage()
        self.assertEqual(set(result), set(self.pins))
        for relative, original in FIXTURES.items():
            self.assertEqual((self.root / relative).read_bytes(), original.encode())
            patched = (self.dest / relative).read_bytes()
            self.assertEqual(result[relative]["staged_sha256"], hashlib.sha256(patched).hexdigest())
            compile(patched, relative, "exec")
        self.assertIn("max_retries = 0", (self.dest / "tools/terminal_tool.py").read_text())
        model = (self.dest / "model_tools.py").read_text()
        self.assertLess(model.index("protected_entry("), model.index("coerce_tool_args("))
        self.assertNotIn("dispatch_connector_call(", model)

    def test_last_source_drift_refuses_before_writing(self):
        p = self.root / "tools/terminal_tool.py"
        p.write_text(FIXTURES["tools/terminal_tool.py"] + "\n# drift")
        with self.assertRaises(EvidenceRefused):
            self.stage()
        self.assertFalse(self.dest.exists())

    def test_anchor_drift_even_with_new_digest_refused(self):
        p = self.root / "model_tools.py"
        data = FIXTURES["model_tools.py"].replace("coerce_tool_args(", "other_coercion(")
        p.write_bytes(data.encode())
        self.pins["model_tools.py"] = hashlib.sha256(data.encode()).hexdigest()
        with self.assertRaises(EvidenceRefused):
            self.stage()
        self.assertFalse(self.dest.exists())

    def test_destination_inside_source_refused(self):
        self.dest = self.root / "candidate"
        with self.assertRaises(EvidenceRefused):
            self.stage()
        self.assertFalse(self.dest.exists())

    def test_existing_destination_refused(self):
        self.dest.mkdir()
        with self.assertRaises(EvidenceRefused):
            self.stage()

    def test_partial_source_pins_refused(self):
        del self.pins["model_tools.py"]
        with self.assertRaises(EvidenceRefused):
            self.stage()
