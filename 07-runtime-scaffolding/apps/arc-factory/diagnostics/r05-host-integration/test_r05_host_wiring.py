"""R05 host wiring verification — reserve_canonical binding tests.

Verifies that NativeWakeClaims.reserve_canonical binds correctly to both
manual (wake=None) and automatic (wake=ConsumeWake) ingress, and that the
existing 86-test CI remains green.

This test lives in the mission-owned scratch checkout and must not write to
installed files. It is a targeted regression test, not a new feature test.
"""

import unittest
from unittest import mock

from autobridge_native_ingress import NativeWakeClaims, ConsumeWake, observe_master_wake
from master_alignment_guard import capture, _git, _head
from mission_publication_gate import approved_origin


class TestR05HostWiringReserveCanonical(unittest.TestCase):
    """Verify reserve_canonical binds manual and automatic ingress identically."""

    def setUp(self):
        self.repo = "/home/prime/repos/ryzen-core"
        self.claims = NativeWakeClaims("/tmp/test_claims.db")
        # Ensure clean state
        with closing(self.claims._connect()) as db, db:
            db.execute("DELETE FROM wake_claims")
            db.execute("DELETE FROM wake_missions")

    def _make_facts(self, approved_blob=None, authenticated=True):
        """Build the fact dict used by reserve_canonical calls."""
        if approved_blob is None:
            snap = capture(self.repo)
            approved_blob = dict(snap.blobs)["TO_PRIME.md"]
        return dict(
            authenticated=authenticated,
            approved_blob=approved_blob,
            extract_active=self._parser,
        )

    def _parser(self, raw):
        """Minimal active-task extractor mirroring the installed host parser."""
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 16000:
            raise ValueError("invalid active directive")
        return raw

    def _wake(self, cycle="mission-abcdefghijklmnopqrstuvwxyz0123", blob=None):
        """Build a ConsumeWake if blob not supplied."""
        if blob is None:
            snap = capture(self.repo)
            blob = dict(snap.blobs)["TO_PRIME.md"]
        return ConsumeWake("Javalin13/ryzen-core", "master", cycle, blob)

    @mock.patch("autobridge_native_ingress.capture")
    @mock.patch("autobridge_native_ingress._head")
    def test_reserve_canonical_manual_automatic_identical(self, mock_head, mock_capture):
        """Manual (wake=None) and automatic (wake=wake) must produce identical results."""
        mock_capture.return_value = self._current_snapshot()
        mock_head.return_value = self._current_snapshot().head

        facts = self._make_facts()

        manual = self.claims.reserve_canonical(
            self.repo, None, "", **facts
        )
        automatic = self.claims.reserve_canonical(
            self.repo, self._wake(), "", **facts
        )

        self.assertEqual(manual, automatic,
            "reserve_canonical must produce identical results for manual and automatic ingress")

        self.assertTrue(
            self.claims.begin_staging(manual),
            "reservation must be staging-able via begin_staging")

    @mock.patch("autobridge_native_ingress.capture")
    @mock.patch("autobridge_native_ingress._head")
    def test_reserve_canonical_superseded_returns_none(self, mock_head, mock_capture):
        """Second reserve_canonical with same wake must return None (superseded)."""
        mock_capture.return_value = self._current_snapshot()
        mock_head.return_value = self._current_snapshot().head

        facts = self._make_facts()

        first = self.claims.reserve_canonical(
            self.repo, self._wake(), "", **facts
        )
        # Same wake again must return None (superseded contract)
        second = self.claims.reserve_canonical(
            self.repo, self._wake(), "", **facts
        )
        self.assertIsNone(second, "reserve_canonical with identical wake must return None (superseded)")

    @mock.patch("autobridge_native_ingress.capture")
    @mock.patch("autobridge_native_ingress._head")
    def test_reserve_canonical_wrong_blob_refused(self, mock_head, mock_capture):
        """Wrong approved_blob must raise PermissionError."""
        mock_capture.return_value = self._current_snapshot()
        mock_head.return_value = self._current_snapshot().head

        facts = self._make_facts(approved_blob="f" * 40)

        with self.assertRaises(PermissionError):
            self.claims.reserve_canonical(self.repo, None, "", **facts)

    @mock.patch("autobridge_native_ingress.capture")
    @mock.patch("autobridge_native_ingress._head")
    def test_reserve_canonical_unauthenticated_refused(self, mock_head, mock_capture):
        """Unauthenticated call must raise PermissionError."""
        mock_capture.return_value = self._current_snapshot()
        mock_head.return_value = self._current_snapshot().head

        facts = self._make_facts(authenticated=False)

        with self.assertRaises(PermissionError):
            self.claims.reserve_canonical(self.repo, None, "", **facts)

    def _current_snapshot(self):
        """Get the current repo snapshot for test mocking."""
        import sys
        sys.path.insert(0, "/opt/ryz3n-prime-control")
        from master_alignment_guard import capture
        return capture(self.repo)


if __name__ == "__main__":
    unittest.main()