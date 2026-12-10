import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path
from autobridge_wake import ConsumeWake, DirectiveRevision, WakeClaims


class WakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "claims.sqlite"
        self.store = WakeClaims(self.path)

    def admit(self, digest="d" * 64, head="a" * 40, **overrides):
        wake = ConsumeWake("Javalin13/ryzen-core", "master", "a" * 40, "b" * 40)
        current = DirectiveRevision(head, "b" * 40, digest)
        facts = dict(authenticated=True, actionable=True, is_ancestor=True,
                     observed_wake_blob=wake.blob, observed_wake_active_digest=digest)
        facts.update(overrides)
        return self.store.admit(wake, current, "", **facts)

    def test_invalid_before_claim(self):
        for bad in (dict(authenticated=False), dict(actionable=False),
                    dict(is_ancestor=False), dict(observed_wake_blob="c" * 40),
                    dict(observed_wake_active_digest="e" * 64)):
            with self.assertRaises(ValueError):
                self.admit(**bad)
        self.assertIsNotNone(self.admit())

    def test_duplicate_and_receipt_only_head_advance(self):
        self.assertIsNotNone(self.admit())
        self.assertIsNone(self.admit(head="c" * 40))

    def test_concurrent_claim_and_dispatch(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(lambda _: self.admit(), range(16)))
            self.assertEqual(sum(c is not None for c in claims), 1)
            starts = list(pool.map(lambda _: self.store.begin_dispatch("d" * 64), range(16)))
            self.assertEqual(sum(starts), 1)

    def test_restart_and_uncertain_effect(self):
        d = self.admit()
        self.assertTrue(self.store.begin_dispatch(d))
        self.store = WakeClaims(self.path)
        self.assertIsNone(self.admit())
        self.assertFalse(self.store.begin_dispatch(d))
        self.assertEqual(self.store.status(d), ("dispatch_started", None))

    def test_receipt_is_separate_and_immutable(self):
        d = self.admit()
        self.assertFalse(self.store.mark_receipted(d, "ref"))
        self.assertTrue(self.store.begin_dispatch(d))
        self.assertTrue(self.store.mark_dispatched(d))
        self.store = WakeClaims(self.path)
        self.assertTrue(self.store.mark_receipted(d, "ref"))
        self.assertFalse(self.store.mark_receipted(d, "other"))
        self.assertEqual(self.store.status(d), ("receipted", "ref"))

    def test_changed_cycle(self):
        self.assertIsNotNone(self.admit())
        self.assertIsNotNone(self.admit(digest="e" * 64))

    def test_persistence_failure(self):
        with self.assertRaises(sqlite3.Error):
            WakeClaims(Path(self.tmp.name) / "missing" / "state.sqlite")
        self.store.path = Path(self.tmp.name) / "missing" / "state.sqlite"
        with self.assertRaises(sqlite3.Error):
            self.admit()


if __name__ == "__main__":
    unittest.main()
