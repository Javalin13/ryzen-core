import tempfile
import unittest
from pathlib import Path

from diagnostics import r05_native_route_preflight as probe


class NativeRoutePreflightTests(unittest.TestCase):
    def test_exact_native_signature(self):
        self.assertTrue(probe.route_signature(
            b"async def admit_route_wake(runner, adapter, source, text, producer, metadata=None, *, request_id=None, replay=None): pass"))
        self.assertFalse(probe.route_signature(
            b"async def admit_route_wake(runner, adapter): pass"))
        self.assertFalse(probe.route_signature(
            b"def admit_route_wake(runner, adapter, source, text, producer, metadata=None, *, request_id=None, replay=None): pass"))

    def test_missing_files_are_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = probe.inspect(Path(tmp), Path(tmp))
        self.assertEqual(set(result.values()), {"UNAVAILABLE"})

    def test_wrong_bytes_are_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "dispatch_freshness.py").write_text("different")
            result = probe.inspect(p, p)
        self.assertTrue(result["dispatcher"].startswith("MISMATCH "))
