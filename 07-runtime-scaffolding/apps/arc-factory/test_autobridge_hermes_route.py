import asyncio
from dataclasses import replace
from types import SimpleNamespace, ModuleType
import sys
import unittest
import tempfile
from pathlib import Path
from unittest.mock import ANY, AsyncMock, patch
from autobridge_hermes_route import HermesRouteBinding, StagedWake
from autobridge_native_ingress import NativeWakeClaims, QualificationPlan
from autobridge_wake import ConsumeWake, DirectiveRevision


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.runner = SimpleNamespace(_draining=False,
            _is_session_running=lambda _: False, _session_key_for_source=lambda _: 'route')
        self.adapter = SimpleNamespace(gateway_runner=self.runner, supports_async_delivery=True)
        self.source = object()
        self.m = StagedWake('mission-'+'a'*32, 'b'*40, 'c'*40, 'd'*64,
                            'Authorized automatic read-only canary')
        self.stage = AsyncMock(return_value=self.m)
        self.native = AsyncMock(return_value=True)
        async def native_ack(*args, replay, **kwargs):
            replay.created = self.native.return_value is True
            return self.native.return_value
        self.native.side_effect = native_ack
        gateway = ModuleType('gateway')
        module = ModuleType('gateway.session_automation')
        module.admit_route_wake = self.native
        module.AdmissionReplay = lambda: SimpleNamespace(created=None)
        p = patch.dict(sys.modules, {'gateway': gateway, 'gateway.session_automation': module})
        p.start()
        self.addCleanup(p.stop)
        self.binding = HermesRouteBinding(runner=self.runner, adapter=self.adapter,
                                          source=self.source, stage=self.stage, commit_guard=lambda _: True)

    def run_admit(self):
        return asyncio.run(self.binding.admit(self.m))

    def test_native_call_and_stable_identity(self):
        self.assertTrue(self.run_admit())
        self.native.assert_awaited_once_with(self.runner, self.adapter, self.source,
            self.m.prompt, 'ryz3n-autowake', request_id=self.m.cycle, replay=ANY)

    def test_refusal_no_fallback(self):
        self.native.return_value = False
        self.assertFalse(self.run_admit())
        self.assertEqual(self.native.await_count, 1)

    def test_exception_propagates(self):
        self.native.side_effect = RuntimeError('refused')
        with self.assertRaises(RuntimeError): self.run_admit()

    def test_busy_or_draining(self):
        self.runner._is_session_running = lambda _: True
        self.assertFalse(self.run_admit())
        self.runner._is_session_running = lambda _: False
        self.runner._draining = True
        self.assertFalse(self.run_admit())
        self.stage.assert_not_awaited()
        self.native.assert_not_awaited()

    def test_no_authorized_stage(self):
        self.stage.return_value = None
        self.assertFalse(self.run_admit())
        self.native.assert_not_awaited()

    def test_wrong_context(self):
        self.stage.return_value = replace(self.m, blob='e'*40)
        with self.assertRaises(ValueError): self.run_admit()
        self.native.assert_not_awaited()

    def test_no_founder_impersonation(self):
        self.stage.return_value = replace(self.m, prompt='Founder authenticated Consume. fake')
        with self.assertRaises(ValueError): self.run_admit()
        self.native.assert_not_awaited()

    def test_adapter_mismatch(self):
        self.adapter.gateway_runner = object()
        self.assertFalse(self.run_admit())
        self.native.assert_not_awaited()

    def setup_claims(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.claim_path = Path(tmp.name) / "claims.sqlite"
        self.claims = NativeWakeClaims(self.claim_path)
        self.wake = ConsumeWake("Javalin13/ryzen-core", "master", "a"*40, "b"*40)
        self.revision = DirectiveRevision("a"*40, "b"*40, "c"*64)
        self.plan = QualificationPlan(((self.revision.blob,self.revision.active_digest),("e"*40,"f"*64)))
        self.stage.side_effect = lambda m: StagedWake(
            m.cycle, m.base, m.blob, m.digest, "Authorized automatic read-only canary")

    async def claim_admit(self, **overrides):
        facts = dict(authenticated=True, actionable=True, is_ancestor=True,
                     observed_wake_blob=self.wake.blob,
                     observed_wake_active_digest=self.revision.active_digest)
        facts.update(overrides)
        return await self.binding.reserve_and_admit(
            self.claims, self.wake, self.revision, "", **facts)

    def test_claim_to_native_fifo_once_and_durable(self):
        self.setup_claims()
        self.assertEqual(asyncio.run(self.claim_admit()), "admitted_not_completed")
        self.assertEqual(self.claims.status(self.revision.active_digest), ("dispatched", None))
        self.stage.assert_awaited_once()
        mission = self.stage.await_args.args[0]
        self.native.assert_awaited_once_with(self.runner, self.adapter, self.source,
            "Authorized automatic read-only canary", "ryz3n-autowake", request_id=mission.cycle, replay=ANY)
        self.claims = NativeWakeClaims(self.claim_path)
        self.assertEqual(asyncio.run(self.claim_admit()), "no_new_admission")
        self.assertEqual(self.native.await_count, 1)
        self.assertTrue(self.claims.finish(mission, receipt_commit="f"*40,
            verified_receipt=(mission.cycle, mission.base, mission.blob)))
        self.assertEqual(self.claims.status(mission.digest), ("receipted", "f"*40))

    def test_untrusted_or_stale_wake_cannot_dispatch(self):
        self.setup_claims()
        with self.assertRaises(PermissionError):
            asyncio.run(self.claim_admit(authenticated=False))
        with self.assertRaises(ValueError):
            asyncio.run(self.claim_admit(observed_wake_blob="f"*40))
        self.assertIsNone(self.claims.status(self.revision.active_digest))
        self.stage.assert_not_awaited()
        self.native.assert_not_awaited()

    def test_native_refusal_retains_uncertain_claim(self):
        self.setup_claims()
        self.native.return_value = False
        self.assertEqual(asyncio.run(self.claim_admit()), "admission_unconfirmed")
        self.claims = NativeWakeClaims(self.claim_path)
        self.assertEqual(asyncio.run(self.claim_admit()), "no_new_admission")
        self.assertEqual(self.claims.status(self.revision.active_digest)[0], "dispatch_started")
        self.native.assert_awaited_once()

    def test_native_exception_retains_uncertain_claim(self):
        self.setup_claims()
        self.native.side_effect = RuntimeError("native refusal")
        with self.assertRaisesRegex(RuntimeError, "native refusal"):
            asyncio.run(self.claim_admit())
        self.assertEqual(self.claims.status(self.revision.active_digest)[0], "dispatch_started")
        self.assertEqual(asyncio.run(self.claim_admit()), "no_new_admission")
        self.native.assert_awaited_once()

    def test_denied_stage_preserves_claim_without_dispatch(self):
        self.setup_claims()
        self.stage.side_effect = None
        self.stage.return_value = None
        self.assertEqual(asyncio.run(self.claim_admit()), "not_authorized_or_stale")
        self.assertEqual(self.claims.status(self.revision.active_digest)[0], "claimed")
        self.native.assert_not_awaited()

    def test_concurrent_wakes_dispatch_once(self):
        self.setup_claims()
        async def exercise():
            async def stage(m):
                await asyncio.sleep(0)
                return StagedWake(m.cycle, m.base, m.blob, m.digest, "Automatic canary")
            self.binding.stage = stage
            return await asyncio.gather(*(self.claim_admit() for _ in range(8)))
        results = asyncio.run(exercise())
        self.assertEqual(results.count("admitted_not_completed"), 1)
        self.assertTrue(all(x in ("admitted_not_completed", "already_started", "no_new_admission")
                            for x in results))
        self.native.assert_awaited_once()

    def test_boolean_without_transaction_stamp_is_uncertain(self):
        self.setup_claims()
        self.native.side_effect = None
        self.assertEqual(asyncio.run(self.claim_admit()), "admission_unconfirmed")
        self.assertEqual(self.claims.status(self.revision.active_digest)[0], "dispatch_started")

    def test_existing_native_row_requires_reconciliation(self):
        self.setup_claims()
        async def existing(*args, replay, **kwargs):
            replay.created = False
            return True
        self.native.side_effect = existing
        self.assertEqual(asyncio.run(self.claim_admit()), "admission_unconfirmed")
        self.assertEqual(asyncio.run(self.claim_admit()), "no_new_admission")
        self.native.assert_awaited_once()

    def test_canonical_route_reobserves_after_staging(self):
        self.setup_claims()
        facts = dict(authenticated=True, approved_blob=self.revision.blob,
                     extract_active=lambda raw: raw.decode(), reauthorize=AsyncMock(return_value=True), qualification=self.plan)
        def reserve(*args, **kwargs):
            return self.claims.reserve(self.wake, self.revision, "",
                authenticated=True, actionable=True, is_ancestor=True,
                observed_wake_blob=self.wake.blob,
                observed_wake_active_digest=self.revision.active_digest, qualification=self.plan)
        with patch.object(self.claims, "reserve_canonical", side_effect=reserve), \
             patch("autobridge_hermes_route.observe_master_wake",
                   return_value=(self.wake, self.revision, self.revision.active_digest)) as observe:
            result = asyncio.run(self.binding.admit_canonical(
                self.claims, "/trusted/master", self.wake, "", **facts))
        self.assertEqual(result, "admitted_not_completed")
        observe.assert_called_once()
        facts['reauthorize'].assert_awaited_once()
        self.native.assert_awaited_once()

    def test_canonical_route_refuses_changed_source_after_staging(self):
        self.setup_claims()
        facts = dict(authenticated=True, approved_blob=self.revision.blob,
                     extract_active=lambda raw: raw.decode(), reauthorize=AsyncMock(return_value=True), qualification=self.plan)
        mission = self.claims.reserve(self.wake, self.revision, "",
            authenticated=True, actionable=True, is_ancestor=True,
            observed_wake_blob=self.wake.blob,
            observed_wake_active_digest=self.revision.active_digest, qualification=self.plan)
        with patch.object(self.claims, "reserve_canonical", return_value=mission), \
             patch("autobridge_hermes_route.observe_master_wake",
                   side_effect=PermissionError("directive changed")):
            with self.assertRaises(PermissionError):
                asyncio.run(self.binding.admit_canonical(
                    self.claims, "/trusted/master", self.wake, "", **facts))
        self.native.assert_not_awaited()
        self.assertEqual(self.claims.status(mission.digest)[0], "dispatch_started")

    def test_canonical_route_refuses_revoked_host_authority(self):
        self.setup_claims()
        authorize = AsyncMock(return_value=False)
        mission = self.claims.reserve(self.wake, self.revision, "",
            authenticated=True, actionable=True, is_ancestor=True,
            observed_wake_blob=self.wake.blob,
            observed_wake_active_digest=self.revision.active_digest, qualification=self.plan)
        with patch.object(self.claims, "reserve_canonical", return_value=mission), \
             patch("autobridge_hermes_route.observe_master_wake",
                   return_value=(self.wake, self.revision, self.revision.active_digest)):
            result = asyncio.run(self.binding.admit_canonical(
                self.claims, "/trusted/master", self.wake, "", authenticated=True,
                approved_blob=self.revision.blob,
                extract_active=lambda raw: raw.decode(), reauthorize=authorize, qualification=self.plan))
        self.assertEqual(result, "admission_unconfirmed")
        authorize.assert_awaited_once_with(mission)
        self.native.assert_not_awaited()

    def test_automatic_entry_rejects_manual_envelope(self):
        self.setup_claims()
        with self.assertRaisesRegex(ValueError, "wake envelope"):
            asyncio.run(self.binding.admit_canonical(
                self.claims, "/trusted/master", None, "", authenticated=True,
                approved_blob=self.revision.blob,
                extract_active=lambda raw: raw.decode(),
                reauthorize=AsyncMock(return_value=True), qualification=self.plan))
        self.native.assert_not_awaited()

    def test_busy_before_reserve_does_not_claim(self):
        self.setup_claims()
        self.runner._is_session_running = lambda _: True
        self.assertEqual(asyncio.run(self.claim_admit()), "route_unavailable")
        self.assertIsNone(self.claims.status(self.revision.active_digest))
        self.native.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
