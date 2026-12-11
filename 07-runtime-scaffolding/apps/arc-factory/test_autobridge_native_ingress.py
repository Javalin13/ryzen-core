import asyncio
from dataclasses import replace
import concurrent.futures
import tempfile
import subprocess
import hashlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from master_alignment_guard import Snapshot
from autobridge_wake import ConsumeWake, DirectiveRevision
from autobridge_native_ingress import NativeWakeClaims, deliver_once, observe_master_wake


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

    def remote_fixture(self):
        mission = self.reserve()
        self.assertEqual(self.run_delivery(mission), "admitted_not_completed")
        head = "c"*40
        snap = Snapshot(head, (("TO_PRIME.md", mission.blob), ("FROM_PRIME.md", "d"*40)))
        result = SimpleNamespace(returncode=0, stdout=
            "AMBER: reported AMBER; receipt verified on remote main " + head[:12] +
            ". Current instruction. LUX review required. Sync")
        return mission, snap, result

    def reconcile(self, mission, snap, result, *, after=None, origin=True, actual_blob=None):
        with patch("autobridge_native_ingress.approved_origin", return_value=origin), \
             patch("autobridge_native_ingress.capture", side_effect=[snap, after or snap]), \
             patch("autobridge_native_ingress._git", return_value=(actual_blob or mission.blob).encode()), \
             patch("autobridge_native_ingress._head", return_value=snap.head), \
             patch("autobridge_native_ingress.subprocess.run", return_value=result) as verifier:
            receipt = self.claims.reconcile_remote_receipt(mission, "/trusted/master")
            if verifier.called:
                self.assertEqual(verifier.call_args.args[0][-3:], ["--verify", mission.cycle, mission.base])
            return receipt

    def test_concurrent_staging_side_effect_once(self):
        mission = self.reserve()
        async def exercise():
            count = 0
            async def stage(m):
                nonlocal count
                count += 1
                await asyncio.sleep(0)
                return True
            async def admit(m):
                return True
            results = await asyncio.gather(*(deliver_once(self.claims, mission,
                stage_and_authorize=stage, native_admit=admit) for _ in range(8)))
            self.assertEqual(count, 1)
            self.assertEqual(results.count("admitted_not_completed"), 1)
            self.assertEqual(results.count("already_started"), 7)
        asyncio.run(exercise())

    def test_uncertain_staging_survives_restart_without_replay(self):
        mission = self.reserve()
        async def stage(m):
            raise RuntimeError("staging interrupted")
        async def admit(m):
            self.fail("uncertain stage must not admit")
        with self.assertRaisesRegex(RuntimeError, "staging interrupted"):
            asyncio.run(deliver_once(self.claims, mission,
                stage_and_authorize=stage, native_admit=admit))
        self.claims = NativeWakeClaims(self.path)
        self.assertEqual(self.claims.status(mission.digest)[0], "staging")
        self.assertIsNone(self.reserve())
        self.assertEqual(self.run_delivery(mission), "already_started")

    def test_wrong_cycle_never_invokes_remote_verifier(self):
        m, snap, result = self.remote_fixture()
        with patch("autobridge_native_ingress.approved_origin") as origin:
            self.assertIsNone(self.claims.reconcile_remote_receipt(
                replace(m, cycle="mission-" + "f"*32), "/trusted/master"))
            origin.assert_not_called()

    def test_installed_verifier_closes_exact_dispatched_claim(self):
        m, snap, result = self.remote_fixture()
        receipt = self.reconcile(m, snap, result)
        self.assertEqual(receipt.observed_main, snap.head)
        self.assertEqual(receipt.mission, m)
        self.assertEqual(receipt.reported_disposition, "AMBER")
        self.assertTrue(receipt.current_instruction)
        self.claims = NativeWakeClaims(self.path)
        self.assertEqual(self.claims.status(m.digest), ("receipted", snap.head))
        self.assertIsNone(self.reconcile(m, snap, result))

    def test_failed_or_unrelated_verifier_never_closes(self):
        m, snap, result = self.remote_fixture()
        for bad in (SimpleNamespace(returncode=1, stdout=result.stdout),
                    SimpleNamespace(returncode=0, stdout="PASS"),
                    SimpleNamespace(returncode=0, stdout=result.stdout.replace(snap.head[:12], "f"*12)),
                    SimpleNamespace(returncode=0, stdout=result.stdout.replace("reported AMBER", "reported BLOCKED"))):
            self.assertIsNone(self.reconcile(m, snap, bad))
            self.assertEqual(self.claims.status(m.digest)[0], "dispatched")

    def test_moving_remote_never_closes(self):
        m, snap, result = self.remote_fixture()
        after = replace(snap, head="e"*40)
        self.assertIsNone(self.reconcile(m, snap, result, after=after))
        self.assertEqual(self.claims.status(m.digest)[0], "dispatched")

    def test_wrong_origin_or_directive_never_closes(self):
        m, snap, result = self.remote_fixture()
        with self.assertRaises(PermissionError):
            self.reconcile(m, snap, result, origin=False)
        with self.assertRaises(ValueError):
            self.reconcile(m, snap, result, actual_blob="f"*40)
        self.assertEqual(self.claims.status(m.digest)[0], "dispatched")

    def test_historical_blocked_receipt_is_transport_not_success(self):
        m, snap, result = self.remote_fixture()
        result.stdout = result.stdout.replace("AMBER: reported AMBER", "BLOCKED: reported BLOCKED").replace(
            "Current instruction.", "Historical receipt; instruction superseded.")
        receipt = self.reconcile(m, snap, result)
        self.assertEqual(receipt.reported_disposition, "BLOCKED")
        self.assertFalse(receipt.current_instruction)
        self.assertEqual(self.claims.status(m.digest)[0], "receipted")


class CanonicalObservationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Offline fixture")
        self.first = self.commit("action A", "history 1")
        self.current = self.commit("action A", "history 2")
        self.claims = NativeWakeClaims(self.root / "shared.sqlite")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args],
            stderr=subprocess.PIPE).decode().strip()

    def commit(self, active, history):
        (self.repo / "TO_PRIME.md").write_text(active + "\n# HISTORY\n" + history + "\n")
        (self.repo / "FROM_PRIME.md").write_text("receipt fixture\n")
        self.git("add", ".")
        self.git("commit", "-qm", active + " " + history)
        head = self.git("rev-parse", "HEAD")
        return Snapshot(head, tuple((p, self.git("rev-parse", head + ":" + p))
            for p in ("TO_PRIME.md", "FROM_PRIME.md")))

    @staticmethod
    def parser(raw):
        return raw.decode().split("\n# HISTORY\n", 1)[0]

    def wake(self, snapshot):
        return ConsumeWake("Javalin13/ryzen-core", "master", snapshot.head,
                           dict(snapshot.blobs)["TO_PRIME.md"])

    def observe(self, wake=None, *, auth=True, approved=None, moving=False):
        with patch("autobridge_native_ingress.approved_origin", return_value=True), \
             patch("autobridge_native_ingress.capture", return_value=self.current), \
             patch("autobridge_native_ingress._head", return_value="f"*40 if moving else self.current.head):
            return observe_master_wake(self.repo, wake, authenticated=auth,
                approved_blob=approved or dict(self.current.blobs)["TO_PRIME.md"],
                extract_active=self.parser)

    def test_real_git_history_only_wake_has_same_active_digest(self):
        wake, current, observed = self.observe(self.wake(self.first))
        self.assertEqual(wake.commit, self.first.head)
        self.assertEqual(current.commit, self.current.head)
        self.assertEqual(current.active_digest, hashlib.sha256(b"action A").hexdigest())
        self.assertEqual(observed, current.active_digest)

    def test_manual_and_auto_share_exact_durable_reservation(self):
        with patch("autobridge_native_ingress.approved_origin", return_value=True), \
             patch("autobridge_native_ingress.capture", return_value=self.current), \
             patch("autobridge_native_ingress._head", return_value=self.current.head):
            facts = dict(authenticated=True, approved_blob=dict(self.current.blobs)["TO_PRIME.md"],
                         extract_active=self.parser)
            manual = self.claims.reserve_canonical(self.repo, None, "", **facts)
            automatic = self.claims.reserve_canonical(self.repo, self.wake(self.first), "", **facts)
            self.assertEqual(manual, automatic)
            self.assertTrue(self.claims.begin_staging(manual))
            self.assertIsNone(self.claims.reserve_canonical(self.repo, self.wake(self.first), "", **facts))

    def test_superseded_action_and_wrong_object_refused(self):
        with self.assertRaisesRegex(ValueError, "blob does not match"):
            self.observe(replace(self.wake(self.first), blob=dict(self.current.blobs)["TO_PRIME.md"]))
        self.current = self.commit("action B", "history 3")
        with self.assertRaisesRegex(ValueError, "superseded"):
            self.observe(self.wake(self.first))

    def test_unrelated_git_branch_refused(self):
        self.git("checkout", "--detach", self.first.head)
        fork = self.commit("action A", "fork")
        with self.assertRaises(subprocess.CalledProcessError):
            self.observe(self.wake(fork))

    def test_auth_scope_and_remote_movement_refused(self):
        with self.assertRaises(PermissionError):
            self.observe(auth=False)
        with self.assertRaises(PermissionError):
            self.observe(approved="f"*40)
        with self.assertRaisesRegex(RuntimeError, "remote moved"):
            self.observe(moving=True)

    def test_unauthenticated_input_does_not_fetch(self):
        with patch("autobridge_native_ingress.capture") as capture:
            with self.assertRaises(PermissionError):
                observe_master_wake(self.repo, None, authenticated=False,
                    approved_blob="a"*40, extract_active=self.parser)
            capture.assert_not_called()


if __name__ == '__main__':
    unittest.main()
