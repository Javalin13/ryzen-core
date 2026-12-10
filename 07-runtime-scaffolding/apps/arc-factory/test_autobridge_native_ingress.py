import asyncio
from dataclasses import replace
import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from autobridge_wake import ConsumeWake, DirectiveRevision
from autobridge_native_ingress import NativeWakeClaims, deliver_once


class NativeHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'wake.sqlite'
        self.claims = NativeWakeClaims(self.path)

    def reserve(self, digest='d'*64, **overrides):
        wake = ConsumeWake('Javalin13/ryzen-core', 'master', 'a'*40, 'b'*40)
        rev = DirectiveRevision('a'*40, 'b'*40, digest)
        facts = dict(authenticated=True, actionable=True, is_ancestor=True,
                     observed_wake_blob=wake.blob, observed_wake_active_digest=digest)
        facts.update(overrides)
        return self.claims.reserve(wake, rev, '', **facts)

    def run_delivery(self, mission, *, approved=True, admitted=True):
        async def stage(m):
            self.assertEqual(m, mission)
            return approved
        async def admit(m):
            self.assertEqual(m, mission)
            return admitted
        return asyncio.run(deliver_once(self.claims, mission,
                           stage_and_authorize=stage, native_admit=admit))

    def close(self, mission):
        return self.claims.finish(mission, receipt_commit='c'*40,
            verified_receipt=(mission.cycle, mission.base, mission.blob))

    def test_denial_and_stale(self):
        with self.assertRaises(PermissionError): self.reserve(authenticated=False)
        with self.assertRaises(ValueError): self.reserve(observed_wake_blob='e'*40)
        m = self.reserve()
        self.assertEqual(self.run_delivery(m, approved=False), 'not_authorized_or_stale')
        self.assertEqual(self.claims.status(m.digest)[0], 'claimed')

    def test_busy_and_two_feedback_cycles(self):
        m = self.reserve()
        self.assertIsNone(self.reserve('e'*64))
        self.assertEqual(self.run_delivery(m), 'admitted_not_completed')
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve('e'*64))
        self.assertTrue(self.close(m))
        self.assertIsNone(self.reserve())
        second = self.reserve('e'*64)
        self.assertNotEqual(second.cycle, m.cycle)
        self.assertEqual(self.run_delivery(second), 'admitted_not_completed')

    def test_restart_before_dispatch_retains_cycle(self):
        m = self.reserve()
        self.claims = NativeWakeClaims(self.path)
        self.assertEqual(self.reserve(), m)

    def test_uncertain_admission_never_replayed(self):
        m = self.reserve()
        self.assertEqual(self.run_delivery(m, admitted=False), 'admission_unconfirmed')
        self.claims = NativeWakeClaims(self.path)
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve('e'*64))
        self.assertEqual(self.claims.status(m.digest)[0], 'dispatch_started')

    def test_wrong_pinned_context_cannot_start(self):
        m = self.reserve()
        self.assertEqual(self.run_delivery(replace(m, cycle="mission-"+"f"*32)),
                         "already_started")
        self.assertEqual(self.claims.status(m.digest)[0], "claimed")
        self.assertEqual(self.run_delivery(m), "admitted_not_completed")

    def test_wrong_receipt_cannot_close(self):
        m = self.reserve()
        self.run_delivery(m)
        with self.assertRaises(ValueError):
            self.claims.finish(m, receipt_commit='c'*40,
                verified_receipt=('mission-'+'f'*32, m.base, m.blob))
        self.assertEqual(self.claims.status(m.digest)[0], 'dispatched')
        self.assertTrue(self.close(m))
        self.assertFalse(self.close(m))

    def test_concurrent_different_digests_one_active(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(self.reserve, ['%064x' % i for i in range(1,17)]))
        self.assertEqual(sum(m is not None for m in results), 1)

    def test_concurrent_dispatch_once(self):
        m = self.reserve()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.run_delivery(m), range(16)))
        self.assertEqual(results.count('admitted_not_completed'), 1)
        self.assertEqual(results.count('already_started'), 15)


if __name__ == '__main__':
    unittest.main()
