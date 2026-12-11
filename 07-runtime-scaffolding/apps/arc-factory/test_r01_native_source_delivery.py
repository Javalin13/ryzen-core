"""Offline exact-patch fixture: no live GitHub, publisher or model calls."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from diagnostics import r01_native_source_delivery as runner


class NativeDeliveryRunnerTests(unittest.TestCase):
    def fixture(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name)
        actual = Path(__file__).resolve().parent
        for path in (runner.PATCH, runner.SOURCE, runner.TEST,
                     runner.ROOT + "master_alignment_guard.py"):
            target = work / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if path == runner.PATCH:
                # The actual admitted checkout may omit this tracked file.
                target.write_bytes(subprocess.check_output(
                    ["git", "-C", str(actual), "cat-file", "blob", runner.PATCH_BLOB],
                    stderr=subprocess.STDOUT))
            else:
                shutil.copyfile(actual / path.removeprefix(runner.ROOT), target)
        def git(*args):
            return subprocess.check_output(["git", "-C", str(work), *args],
                                           stderr=subprocess.STDOUT).strip()
        git("init", "-q")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "user.name", "Offline fixture")
        # Same test must pass both before and after the reviewed delta.
        if runner.blob_hash((work / runner.SOURCE).read_bytes()) == runner.NEW[0]:
            git("apply", "--reverse", runner.PATCH)
        git("add", ".")
        git("commit", "-qm", "exact reviewed baseline fixture")
        return work, git("rev-parse", "HEAD").decode(), git

    def test_exact_patch_from_tree_with_missing_checkout_patch(self):
        work, base, git = self.fixture()
        git("update-index", "--skip-worktree", runner.PATCH)
        (work / runner.PATCH).unlink()
        runner.prepare(work, base)
        self.assertEqual(runner.blob_hash((work / runner.SOURCE).read_bytes()), runner.NEW[0])
        self.assertEqual(runner.blob_hash((work / runner.TEST).read_bytes()), runner.NEW[1])
        runner.check_delta(work)

    def test_dirty_checkout_stops_before_apply(self):
        work, base, git = self.fixture()
        (work / "untracked.txt").write_text("preserve")
        with self.assertRaisesRegex(runner.Blocked, "dirty_checkout"):
            runner.prepare(work, base)
        self.assertEqual(runner.blob_hash((work / runner.SOURCE).read_bytes()), runner.OLD[0])

    def test_pinned_blob_mismatch(self):
        work, base, git = self.fixture()
        with self.assertRaisesRegex(runner.Blocked, "pinned_tree_mismatch"):
            runner.pinned_blob(work, base, runner.PATCH, "a" * 40)

    def test_extra_staged_file_rejected(self):
        work, base, git = self.fixture()
        runner.prepare(work, base)
        (work / "extra.txt").write_text("outside scope")
        git("add", "extra.txt")
        with self.assertRaisesRegex(runner.Blocked, "unexpected_delta_scope"):
            runner.check_delta(work)

    def test_identity_and_regression_summary_fail_closed(self):
        runner.validate_identity("mission-" + "a"*32, "b"*40)
        with self.assertRaisesRegex(runner.Blocked, "invalid_cycle"):
            runner.validate_identity("wrong", "b"*40)
        self.assertEqual(runner.validate_test_output(b"Ran 47 tests in 0.1s\n\nOK\n"), "47")
        for raw in (b"Ran 45 tests in 0.1s\n\nOK\n",
                    b"Ran 47 tests in 0.1s\n\nFAILED\n",
                    b"OK\n"):
            with self.assertRaisesRegex(runner.Blocked, "unexpected_test_result"):
                runner.validate_test_output(raw)
