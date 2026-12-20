"""AutoBridge host producer: real SQLite, mocked Git and native gateway boundaries."""
import asyncio
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import autobridge_auto_host as auto
import autobridge_native_ingress as native
import autobridge_hermes_route as route
from autobridge_wake import ConsumeWake, DirectiveRevision


class AutoHostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.claims = native.NativeWakeClaims(Path(tmp.name)/'claims.db')
        self.base, self.blob, self.digest = 'a'*40, 'b'*40, 'c'*64
        self.plan = native.QualificationPlan(((self.blob,self.digest),('d'*40,'e'*64)))
        self.policy = auto.CanaryPolicy(self.blob,'route','session','runtime',0,0,qualification=self.plan)
        self.current_policy = self.policy
        self.revision = DirectiveRevision(self.base,self.blob,self.digest)
        self.wake = ConsumeWake('Javalin13/ryzen-core','master',self.base,self.blob)
        self.source = types.SimpleNamespace(chat_id='fixture',user_id='fixture',
            platform=types.SimpleNamespace(value='telegram'),chat_type='dm',is_bot=False)
        self.stop_epoch = self.native_epoch = 0
        self.authority = types.SimpleNamespace(epoch='runtime',route_epoch=lambda k:self.native_epoch)
        self.mutate_write = None
        self.runner = types.SimpleNamespace(_running=True,_draining=False,_external_drain_active=False,
            _is_session_running=lambda k:False,_session_key_for_source=lambda s:'route',
            _background_tasks=set(),session_authority=self.authority,
            _route_stop_epoch=lambda k:self.stop_epoch,_is_user_authorized_for_source=lambda s:True)
        self.adapter = types.SimpleNamespace(gateway_runner=self.runner,supports_async_delivery=True)
        self.routed = True
        self.stages = self.calls = 0
        self.replay = True
        self.mutate_stage = self.mutate_revalidation = None
        self.dispatcher = types.ModuleType('dispatch_freshness')
        self.dispatcher.REPO = '/fixture'
        self.dispatcher.active_task_bytes = lambda raw:raw.decode()
        self.dispatcher.stage_pinned = self.stage
        gateway = types.ModuleType('gateway'); gateway.__path__=[]
        automation = types.ModuleType('gateway.session_automation')
        automation.AdmissionReplay = lambda:types.SimpleNamespace(created=None)
        automation.admit_route_wake = self.admit
        agent = types.ModuleType('agent'); agent.__path__=[]
        estop = types.ModuleType('agent.estop'); estop.check_paused=lambda *a:False
        patches = [
            patch.dict(sys.modules,{'dispatch_freshness':self.dispatcher,'gateway':gateway,
                                    'gateway.session_automation':automation,'agent':agent,'agent.estop':estop}),
            patch.object(auto,'read_policy',side_effect=lambda:self.current_policy),
            patch.object(auto,'open_claims',return_value=self.claims),
            patch.object(auto,'bound_route',side_effect=lambda *a:(self.authority,self.adapter,self.source) if self.routed else None),
            patch.object(auto,'observe_master_wake',side_effect=self.observe),
            patch.object(native,'observe_master_wake',side_effect=self.observe),
            patch.object(route,'observe_master_wake',side_effect=self.reobserve),
            patch.object(native,'approved_origin',return_value=True),
            patch.object(native,'capture',return_value=types.SimpleNamespace(head=self.base,blobs={'TO_PRIME.md':self.blob})),
            patch.object(native,'_head',return_value=self.base),
            patch.object(native,'_git',side_effect=lambda repo,*a:self.blob.encode() if a[0]=='rev-parse' else b''),
            patch.object(native.subprocess,'run',return_value=types.SimpleNamespace(returncode=0,
                stdout='AMBER: reported GREEN; receipt verified on remote main '+self.base[:12]+'. Current instruction. LUX review required. Sync'))]
        for p in patches:
            p.start();self.addCleanup(p.stop)

    def observe(self, repo, wake, **kw):
        assert kw['authenticated'] is True and kw['approved_blob']==self.blob
        return wake or self.wake,self.revision,self.digest

    def reobserve(self,*args,**kwargs):
        if self.mutate_revalidation:self.mutate_revalidation()
        return self.observe(*args,**kwargs)

    def stage(self, mission, *, approved_blob, automatic):
        self.stages+=1
        assert automatic and approved_blob==mission.blob
        if self.mutate_stage:self.mutate_stage()
        return 'Reviewed AutoBridge wake. '+mission.cycle+' '+mission.base+'\nPinned task.'

    async def admit(self,runner,adapter,source,text,producer,*,request_id,replay):
        self.calls+=1
        self.assertEqual(producer,'ryz3n-autowake')
        self.assertTrue(text.startswith('Reviewed AutoBridge wake. '+request_id+' '))
        self.assertEqual(self.claims.status(self.digest)[0],'dispatch_started')
        if self.mutate_write:self.mutate_write()
        if replay.ryz3n_commit_guard() is not True:
            return False
        replay.created=self.replay
        return True

    async def test_disabled_no_state_or_network(self):
        self.current_policy=None
        self.assertEqual(await auto.tick(self.runner),'disabled')
        auto.open_claims.assert_not_called()
        auto.observe_master_wake.assert_not_called()

    async def test_native_ack_then_exact_receipt_without_replay(self):
        self.assertEqual(await auto.tick(self.runner),'admitted_not_completed')
        mission,state=self.claims.active_mission()
        self.assertEqual(state,'dispatched')
        self.assertEqual(mission.base,self.base)
        self.assertEqual(await auto.tick(self.runner),'receipt_verified_sync_pending')
        self.assertIsNone(self.claims.active_mission())
        self.assertEqual(await auto.tick(self.runner),'qualification_acceptance_pending')
        self.assertEqual((self.stages,self.calls),(1,1))

    async def test_complete_two_cycles_with_independent_acknowledgements(self):
        async def run_cycle():
            self.assertEqual(await auto.tick(self.runner),'admitted_not_completed')
            mission,state=self.claims.active_mission()
            self.assertEqual(state,'dispatched')
            self.assertEqual(await auto.tick(self.runner),'receipt_verified_sync_pending')
            self.assertEqual(await auto.tick(self.runner),'qualification_acceptance_pending')
            return native.QualificationAcceptance(mission.cycle,mission.base,mission.blob,
                                                  mission.digest,self.base,'accepted')
        first=await run_cycle()
        self.current_policy=replace(self.policy,acceptances=(first,))
        self.base='f'*40
        self.blob,self.digest=self.plan.cycles[1]
        self.revision=DirectiveRevision(self.base,self.blob,self.digest)
        self.wake=ConsumeWake('Javalin13/ryzen-core','master',self.base,self.blob)
        native.capture.return_value=types.SimpleNamespace(head=self.base,blobs={'TO_PRIME.md':self.blob})
        native._head.return_value=self.base
        native.subprocess.run.return_value.stdout='AMBER: reported GREEN; receipt verified on remote main '+self.base[:12]+'. Current instruction. LUX review required. Sync'
        second=await run_cycle()
        self.current_policy=replace(self.policy,acceptances=(first,second))
        self.assertEqual(await auto.tick(self.runner),'qualification_complete')
        self.assertEqual(await auto.tick(self.runner),'qualification_complete')
        self.assertEqual((self.stages,self.calls),(2,2))

    async def test_non_green_receipt_halts_program(self):
        self.assertEqual(await auto.tick(self.runner),'admitted_not_completed')
        native.subprocess.run.return_value.stdout=native.subprocess.run.return_value.stdout.replace('reported GREEN','reported AMBER')
        self.assertEqual(await auto.tick(self.runner),'receipt_verified_sync_pending')
        self.assertEqual(await auto.tick(self.runner),'qualification_halted')
        self.assertEqual(self.calls,1)

    async def test_legacy_policy_cannot_open_claims(self):
        self.current_policy=replace(self.policy,qualification=None)
        self.assertEqual(await auto.tick(self.runner),'qualification_required')
        auto.open_claims.assert_not_called()
        auto.observe_master_wake.assert_not_called()

    async def test_missing_ack_remains_uncertain(self):
        self.replay=None
        self.assertEqual(await auto.tick(self.runner),'admission_unconfirmed')
        self.assertEqual(self.claims.active_mission()[1],'dispatch_started')
        self.assertEqual(await auto.tick(self.runner),'reconciliation_required')
        self.assertEqual(self.calls,1)

    async def test_existing_native_admission_not_new(self):
        self.replay=False
        self.assertEqual(await auto.tick(self.runner),'admission_unconfirmed')
        self.assertEqual(await auto.tick(self.runner),'reconciliation_required')
        self.assertEqual(self.calls,1)

    async def test_revocation_after_staging_retains_slot(self):
        self.mutate_stage=lambda:setattr(self,'current_policy',None)
        with self.assertRaises(RuntimeError):await auto.tick(self.runner)
        self.assertEqual(self.claims.active_mission()[1],'staging')
        self.assertEqual(self.calls,0)

    async def test_reauthorization_refusal_before_native_call(self):
        self.mutate_revalidation=lambda:setattr(self,'routed',False)
        self.assertEqual(await auto.tick(self.runner),'admission_unconfirmed')
        self.assertEqual(self.claims.active_mission()[1],'dispatch_started')
        self.assertEqual(self.calls,0)

    async def test_native_write_rechecks_revoked_policy(self):
        self.mutate_write=lambda:setattr(self,'current_policy',None)
        self.assertEqual(await auto.tick(self.runner),'admission_unconfirmed')
        self.assertEqual(self.claims.active_mission()[1],'dispatch_started')
        self.assertEqual(self.calls,1)

    async def test_native_write_rechecks_stop_epoch(self):
        self.mutate_write=lambda:setattr(self,'native_epoch',1)
        self.assertEqual(await auto.tick(self.runner),'admission_unconfirmed')
        self.assertEqual(self.claims.active_mission()[1],'dispatch_started')
        self.assertEqual(self.calls,1)

    async def test_busy_or_untrusted_route_no_claim(self):
        self.routed=False
        self.assertEqual(await auto.tick(self.runner),'route_unavailable')
        self.assertIsNone(self.claims.active_mission())

    async def test_manual_active_claim_blocks_auto(self):
        manual=self.claims.reserve_canonical('/fixture',None,'',authenticated=True,
            approved_blob=self.blob,extract_active=self.dispatcher.active_task_bytes)
        self.assertTrue(self.claims.begin_staging(manual))
        self.assertEqual(await auto.tick(self.runner),'reconciliation_required')
        self.assertEqual((self.stages,self.calls),(0,0))

    async def test_bad_receipt_never_closes(self):
        self.assertEqual(await auto.tick(self.runner),'admitted_not_completed')
        native.subprocess.run.return_value.stdout='invented Sync'
        self.assertEqual(await auto.tick(self.runner),'receipt_pending')
        self.assertEqual(self.claims.active_mission()[1],'dispatched')
        self.assertEqual(self.calls,1)

    async def test_scheduler_single_flight_and_tracked(self):
        event=asyncio.Event()
        async def hold(runner):await event.wait()
        with patch.object(auto.os.path,'lexists',return_value=True),patch.object(auto,'_guarded_tick',side_effect=hold):
            auto.schedule_tick(self.runner)
            first=self.runner._ryz3n_auto_tick
            self.assertIn(first,self.runner._background_tasks)
            auto.schedule_tick(self.runner)
            self.assertIs(self.runner._ryz3n_auto_tick,first)
            event.set();await first;await asyncio.sleep(0)
            self.assertNotIn(first,self.runner._background_tasks)
            auto.schedule_tick(self.runner)
            self.assertIs(self.runner._ryz3n_auto_tick,first)


if __name__=='__main__':unittest.main()
