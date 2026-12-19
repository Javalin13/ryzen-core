"""Offline tests for the read-only R05 target probe (no actual VPS paths)."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).parent / "diagnostics/r05-exact-dispatcher-stage/inspect_target_state.py"
spec = importlib.util.spec_from_file_location("r05_target_state", SOURCE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class TargetStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / "target.py"
        self.old = b"original"
        self.new = b"candidate"
        self.old_id = "git:" + probe.fingerprint(self.old)["git"]
        self.new_id = hashlib.sha256(self.new).hexdigest()

    def state(self, old=None, root=None):
        return probe.inspect_target(root or self.root, self.target.name, old, self.new_id)["state"]

    def test_pinned_manifest_and_tamper(self):
        path = self.root / "manifest.py"
        data = ("MANIFEST = " + repr(tuple(("control", f"f{i}.py", None, self.new_id) for i in range(11)))).encode()
        path.write_bytes(data)
        with patch.object(probe, "MANIFEST_SHA", hashlib.sha256(data).hexdigest()):
            self.assertEqual(len(probe.manifest(path)), 11)
            path.write_bytes(data + b"# modified")
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                probe.manifest(path)

    def test_expected_absent(self):
        self.assertEqual(self.state(), "ORIGINAL")

    def test_unexpected_absent(self):
        self.assertEqual(self.state(self.old_id), "DRIFT")

    def test_original_git(self):
        self.target.write_bytes(self.old)
        self.assertEqual(self.state(self.old_id), "ORIGINAL")

    def test_original_sha256(self):
        self.target.write_bytes(self.old)
        self.assertEqual(self.state("sha256:" + hashlib.sha256(self.old).hexdigest()), "ORIGINAL")

    def test_candidate(self):
        self.target.write_bytes(self.new)
        self.assertEqual(self.state(self.old_id), "CANDIDATE")

    def test_drift(self):
        self.target.write_bytes(b"unexpected")
        self.assertEqual(self.state(self.old_id), "DRIFT")

    def test_symlink(self):
        self.target.symlink_to(self.root / "missing")
        self.assertEqual(self.state(self.old_id), "UNKNOWN")

    def test_directory(self):
        self.target.mkdir()
        self.assertEqual(self.state(self.old_id), "UNKNOWN")

    def test_missing_root_is_not_absent(self):
        self.assertEqual(self.state(root=self.root / "missing"), "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
