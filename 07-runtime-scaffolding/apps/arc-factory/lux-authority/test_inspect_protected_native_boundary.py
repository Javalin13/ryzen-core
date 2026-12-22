import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from inspect_protected_native_boundary import (
    Point, Source, SOURCES, Refused, verify, render,
)


def spec(path, raw, points=None):
    if points is None:
        points = (Point("admission", "admit", 1, 2),)
    return Source(path, hashlib.sha256(raw).hexdigest(), points)


class BoundaryTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = b"def admit():\n    return 'fixture'\n"
        self.path = self.root / "source.py"
        self.path.write_bytes(self.raw)
        self.source = spec("source.py", self.raw)

    def test_exact_pin_and_point(self):
        output = render(verify(self.root, (self.source,)), {"admission"})
        self.assertIn("1: def admit():", output)
        self.assertIn("PINNED_SOURCE_BASELINE=PASS", output)
        self.assertIn("LIVE_INDEPENDENT_EVIDENCE_CUSTODY=UNQUALIFIED", output)

    def test_default_no_source_excerpt(self):
        output = render(verify(self.root, (self.source,)), set())
        self.assertNotIn("return 'fixture'", output)
        self.assertIn("POINT=admission admit 1-2", output)

    def test_digest_drift_refused(self):
        self.path.write_bytes(self.raw + b"# changed\n")
        with self.assertRaisesRegex(Refused, "digest differs"):
            verify(self.root, (self.source,))

    def test_wrong_function_span_refused(self):
        wrong = spec("source.py", self.raw, (Point("admission", "admit", 1, 1),))
        with self.assertRaisesRegex(Refused, "point differs"):
            verify(self.root, (wrong,))

    def test_missing_second_source_refused(self):
        missing = spec("missing.py", self.raw)
        with self.assertRaisesRegex(Refused, "unavailable"):
            verify(self.root, (self.source, missing))

    def test_symlink_refused(self):
        self.path.unlink()
        (self.root / "target.py").write_bytes(self.raw)
        self.path.symlink_to("target.py")
        with self.assertRaises(Refused):
            verify(self.root, (self.source,))

    def test_symlink_parent_refused(self):
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "source.py").write_bytes(self.raw)
        (self.root / "link").symlink_to(nested, target_is_directory=True)
        with self.assertRaises(Refused):
            verify(self.root, (spec("link/source.py", self.raw),))

    def test_nonregular_source_refused(self):
        self.path.unlink()
        os.mkfifo(self.path)
        with self.assertRaisesRegex(Refused, "ordinary file"):
            verify(self.root, (self.source,))

    def test_production_manifest_has_required_sections(self):
        self.assertEqual(len(SOURCES), 7)
        self.assertEqual({p.section for s in SOURCES for p in s.points},
                         {"admission", "execution", "terminal"})
        self.assertTrue(all(len(s.sha256) == 64 for s in SOURCES))


if __name__ == "__main__":
    unittest.main()
