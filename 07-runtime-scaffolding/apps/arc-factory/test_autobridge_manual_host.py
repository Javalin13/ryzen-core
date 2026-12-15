"""Offline host binding tests: real durable claim state; native/remote boundaries mocked."""
import asyncio
from contextvars import ContextVar
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

import autobridge_manual_host as host
import autobridge_native_ingress as native
from autobridge_wake import ConsumeWake, DirectiveRevision


class ManualHostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.claims = native.NativeWakeClaims(Path(tmp.name)/'claims.db')
        self.base, self.blob, self.digest = 'a'*40, 'b'*40, 'c'*64
        self.revision = DirectiveRevision(self.base, self.blob, self.digest)
        self.policy = self.blob
        self.native_epoch = self.epoch = 0
        self.ack = self.owned = True
        self.calls = self.stages = 0
        self.intercept = None
        self.authority = types.SimpleNamespace(route_epoch=lambda key: self.native_epoch,profile_id=str(host.LAUNCH_HOME))
        self.mutate_write = None
        self.source = types.SimpleNamespace(user_id='fixture', chat_id='fixture', platform=types.SimpleNamespace(value='telegram'), chat_type='dm', is_bot=False)
        self.dispatcher = types.ModuleType('dispatch_freshness')
        self.dispatcher.REPO = '/fixture'
        self.dispatcher.active_task_bytes = lambda raw: raw.decode()
        self.dispatcher.stage_pinned = self.stage
        gateway = types.ModuleType('gateway'); gateway.__path__ = []
        authorities = types.ModuleType('gateway.session_authorities'); authorities.active_authority = lambda runner: self.authority
        ingress = types.ModuleType('gateway.session_ingress'); ingress.executing_admission = ContextVar('executing_admission', default=False)
        self.runner = types.SimpleNamespace(
            _session_key_for_source=lambda source: 'route', _route_stop_epoch=lambda key: self.epoch,
            _is_user_authorized_for_source=lambda source: True, _is_session_running=lambda key: False,
            _draining=False, _external_drain_active=False, _hm_estop_gate=lambda *args: None,
            session_authority=self.authority,
            _hm_pending_reply_intercepts=self.pending, _hm_authority_admission=self.admit)
        snap = types.SimpleNamespace(head=self.base, blobs={'TO_PRIME.md': self.blob})
        agent=types.ModuleType('agent');agent.__path__=[]
        estop=types.ModuleType('agent.estop');estop.is_engaged=lambda:False
        self.patches = [
            patch.dict(sys.modules, {'dispatch_freshness': self.dispatcher, 'gateway': gateway,
                                     'gateway.session_authorities': authorities, 'gateway.session_ingress': ingress,
                                     'agent':agent,'agent.estop':estop}),
            patch.object(host, '_root_file', return_value='fixture'),
            patch.object(host, 'approved_blob', side_effect=lambda: self.policy),
            patch.object(host, 'open_claims', return_value=self.claims),
            patch.object(native, 'observe_master_wake', side_effect=self.observe),
            patch.object(host, 'observe_master_wake', side_effect=self.observe),
            patch.object(native, 'approved_origin', return_value=True),
            patch.object(native, 'capture', return_value=snap),
            patch.object(native, '_head', return_value=self.base),
            patch.object(native, '_git', side_effect=lambda repo,*a: self.blob.encode() if a[0]=='rev-parse' else b''),
            patch.object(native.subprocess, 'run', return_value=types.SimpleNamespace(returncode=0,
                stdout='AMBER: reported AMBER; receipt verified on remote main '+self.base[:12]+'. Current instruction. LUX review required. Sync'))]
        for p in self.patches:
            p.start(); self.addCleanup(p.stop)

    def observe(self, repo, wake, **kw):
        assert kw['authenticated'] is True and kw['approved_blob'] == self.blob
        return wake or ConsumeWake('Javalin13/ryzen-core','master',self.base,self.blob), self.revision, self.digest

    def stage(self, mission, *, approved_blob):
        self.stages += 1
        assert mission.blob == approved_blob
        return 'Founder authenticated Consume. '+mission.cycle+' '+mission.base+'\nPinned task.'

    async def pending(self, event, source, key):
        if self.intercept:
            self.intercept()
        return None

    async def admit(self, event, source, key, internal):
        self.calls += 1
        self.assertFalse(internal)
        self.assertTrue(event.text.startswith('Founder authenticated Consume. mission-'))
        self.assertEqual(self.claims.status(self.digest)[0], 'dispatch_started')
        if self.mutate_write:self.mutate_write()
        if event._ryz3n_commit_guard() is not True:
            return True,'native refusal'
        if self.ack:
            event._gateway_accepted = True
            event._on_commit()
            self.assertEqual(self.claims.status(self.digest)[0], 'dispatched')
        return self.owned, 'native reply'

    async def invoke(self):
        return await host.manual_consume(self.runner, types.SimpleNamespace(text='Consume'), self.source)

    async def test_real_claim_closed_only_by_existing_verifier(self):
        result = await self.invoke()
        self.assertTrue(result.endswith('LUX review required. Sync'))
        self.assertEqual(self.claims.status(self.digest), ('receipted', self.base))
        self.assertEqual(await self.invoke(), host.BLOCKED)
        self.assertEqual((self.stages,self.calls),(1,1))

    async def test_no_ack_no_completion_or_replay(self):
        self.ack = False
        self.assertEqual(await self.invoke(), host.BLOCKED)
        self.assertEqual(self.claims.status(self.digest)[0], 'dispatch_started')
        self.assertEqual(await self.invoke(), host.BLOCKED)
        self.assertEqual(self.calls,1)

    async def test_no_native_owner_no_fallback(self):
        self.owned = self.ack = False
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.claims.status(self.digest)[0],'dispatch_started')

    async def test_bad_receipt_stays_dispatched(self):
        native.subprocess.run.return_value.stdout = 'AMBER: invented Sync'
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.claims.status(self.digest)[0],'dispatched')
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.calls,1)

    async def test_policy_revoked_after_staging(self):
        self.intercept = lambda: setattr(self,'policy','d'*40)
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.calls,0)
        self.assertEqual(self.claims.status(self.digest)[0],'staging')

    async def test_stop_epoch_changed(self):
        self.intercept = lambda: setattr(self,'native_epoch',1)
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.calls,0)

    async def test_stale_snapshot(self):
        self.intercept = lambda: setattr(self,'revision',DirectiveRevision('f'*40,self.blob,self.digest))
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.calls,0)

    async def test_unauthorized_no_claim(self):
        self.source.user_id = 'other'
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertIsNone(self.claims.status(self.digest))
        self.assertEqual(self.stages,0)

    async def test_write_guard_refuses_late_revocation(self):
        self.mutate_write=lambda:setattr(self,'policy','d'*40)
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.claims.status(self.digest)[0],'dispatch_started')
        self.assertEqual(self.calls,1)

    async def test_write_guard_refuses_late_stop(self):
        self.mutate_write=lambda:setattr(self,'native_epoch',1)
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertEqual(self.claims.status(self.digest)[0],'dispatch_started')
        self.assertEqual(self.calls,1)

    async def test_secondary_profile_refused(self):
        self.authority.profile_id='/fixture/secondary'
        self.assertEqual(await self.invoke(),host.BLOCKED)
        self.assertIsNone(self.claims.status(self.digest))

    async def test_manual_automatic_reservation_race(self):
        entered, release = threading.Event(), threading.Event()
        def stage(mission,*,approved_blob):
            entered.set()
            if not release.wait(5): raise TimeoutError()
            return self.stage(mission,approved_blob=approved_blob)
        self.dispatcher.stage_pinned = stage
        task = asyncio.create_task(self.invoke())
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait,5))
            wake = ConsumeWake('Javalin13/ryzen-core','master',self.base,self.blob)
            other = await asyncio.to_thread(self.claims.reserve_canonical,'/fixture',wake,'',
                authenticated=True,approved_blob=self.blob,extract_active=self.dispatcher.active_task_bytes)
            self.assertIsNone(other)
            self.assertEqual(await self.invoke(),host.BLOCKED)
        finally:
            release.set()
            result = await task
        self.assertTrue(result.endswith('Sync'))
        self.assertEqual((self.stages,self.calls),(1,1))


if __name__ == '__main__': unittest.main()
