import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from mission_publication_gate import PublicationPolicy, approved_origin, verify_publication


class PublicationGateTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.work), *args],
            stderr=subprocess.STDOUT, text=True).strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name) / "work"
        self.work.mkdir()
        remote = Path(tmp.name) / "remote.git"
        subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Offline fixture")
        self.git("remote", "add", "origin", str(remote))
        (self.work / "TO_PRIME.md").write_text("pinned directive")
        (self.work / "src").mkdir()
        (self.work / "src/implementation.py").write_text("value = 1\n")
        (self.work / "src/test_implementation.py").write_text("assert True\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        blob = self.git("rev-parse", "HEAD:TO_PRIME.md")
        self.ref = "refs/heads/review/fixture"
        self.policy = PublicationPolicy("mission-" + "a"*32, base, blob,
            self.ref, ("src/implementation.py", "src/test_implementation.py"), ("src",))
        # Only the origin allowlist is replaced in this offline fixture. Real
        # Git commands exercise exact ref, fetch, ancestry and worktree checks.
        origin = patch("mission_publication_gate._approved_remote", return_value=True)
        origin.start()
        self.addCleanup(origin.stop)

    def commit_delta(self, *, tests=True, extra=False, delete=False):
        if delete:
            (self.work / "src/implementation.py").unlink()
        else:
            (self.work / "src/implementation.py").write_text("value = 2\n")
        if tests:
            (self.work / "src/test_implementation.py").write_text("assert 2 == 2\n")
        if extra:
            (self.work / "unexpected.txt").write_text("outside scope")
        self.git("add", "-A")
        self.git("commit", "-qm", "candidate")

    def push(self):
        self.git("push", "origin", "HEAD:" + self.ref)

    def test_exact_remote_delta_and_receipt(self):
        self.commit_delta()
        self.push()
        result = verify_publication(self.work, self.policy)
        self.assertTrue(result.delivery_verified, result.reason)
        self.assertEqual(result.evidence.head, self.git("rev-parse", "HEAD"))
        self.assertEqual(result.evidence.changed_paths, self.policy.required_paths)
        self.assertFalse(result.may_cleanup(receipt_verified=False, retention_verified=True))
        self.assertFalse(result.may_cleanup(receipt_verified=True, retention_verified=False))
        self.assertTrue(result.may_cleanup(receipt_verified=True, retention_verified=True))

    def test_local_commit_not_remote(self):
        self.commit_delta()
        result = verify_publication(self.work, self.policy)
        self.assertFalse(result.delivery_verified)
        self.assertFalse(result.may_cleanup(receipt_verified=True, retention_verified=True))

    def test_stale_remote(self):
        self.commit_delta()
        self.push()
        (self.work / "src/implementation.py").write_text("value = 3\n")
        self.git("commit", "-qam", "unpublished")
        self.assertEqual(verify_publication(self.work, self.policy).reason,
                         "remote_commit_mismatch_retain")

    def test_dirty_and_untracked(self):
        self.commit_delta()
        self.push()
        (self.work / "untracked.txt").write_text("retain")
        self.assertEqual(verify_publication(self.work, self.policy).reason,
                         "dirty_checkout_retain")

    def test_empty_delta(self):
        self.assertEqual(verify_publication(self.work, self.policy).reason,
                         "missing_source_delta_retain")

    def test_missing_tests(self):
        self.commit_delta(tests=False)
        self.push()
        self.assertEqual(verify_publication(self.work, self.policy).reason,
                         "required_delta_missing_retain")

    def test_scope_violation(self):
        self.commit_delta(extra=True)
        self.push()
        self.assertEqual(verify_publication(self.work, self.policy).reason,
                         "scope_violation_retain")

    def test_deleted_required_artifact(self):
        self.commit_delta(delete=True)
        self.push()
        self.assertEqual(verify_publication(self.work, self.policy).reason,
                         "required_artifact_not_regular_retain")

    def test_invalid_ref_and_pinned_blob(self):
        self.assertEqual(verify_publication(self.work,
            replace(self.policy, review_ref="refs/heads/main")).reason, "invalid_policy")
        self.assertEqual(verify_publication(self.work,
            replace(self.policy, blob="f"*40)).reason, "admitted_blob_mismatch")

    def test_unapproved_push_destination(self):
        local = self.git("remote", "get-url", "origin")
        self.git("remote", "set-url", "--push", "origin", "https://example.invalid/other.git")
        with patch("mission_publication_gate._approved_remote",
                   side_effect=lambda url: url == local):
            self.assertFalse(approved_origin(self.work))
            self.assertEqual(verify_publication(self.work, self.policy).reason,
                             "unexpected_origin")

    def test_multiple_push_destinations_refused(self):
        local = self.git("remote", "get-url", "origin")
        self.git("remote", "set-url", "--push", "origin", local)
        self.git("remote", "set-url", "--add", "--push", "origin", "https://example.invalid/other.git")
        self.assertFalse(approved_origin(self.work))
        self.assertEqual(verify_publication(self.work, self.policy).reason,
                         "unexpected_origin")

    def test_unapproved_origin(self):
        with patch("mission_publication_gate._approved_remote", return_value=False):
            self.assertEqual(verify_publication(self.work, self.policy).reason,
                             "unexpected_origin")


if __name__ == "__main__":
    unittest.main()
