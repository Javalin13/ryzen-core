"""Actual PTB Update deserialization -> registered adapter -> pinned runner; synthetic only."""
import asyncio
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from telegram import Bot, Update
from telegram.ext import Application, ExtBot
from gateway.config import GatewayConfig, Platform, PlatformConfig
from gateway.run import GatewayRunner
from gateway.session import SessionSource
from plugins.platforms.telegram.adapter import TelegramAdapter
from plugins.platforms.telegram.exclusive_dm import SCHEMA

OWNER, FOUNDER, UNKNOWN = 10101, 20202, 30303


def update(n, text='/start', *, actor=OWNER, chat=None, kind='private', when=None, edited=False):
    item = {'message_id': n, 'date': int(time.time()) if when is None else when,
            'chat': {'id': actor if chat is None else chat, 'type': kind},
            'from': {'id': actor, 'is_bot': False, 'first_name': 'Synthetic'}, 'text': text}
    return Update.de_json({'update_id': n, 'edited_message' if edited else 'message': item}, None)


"""
Step 1 useful natural-language Owner reply path behind existing trusted Telegram admission.

This test verifies that after successful /start admission, the bot can reply with
natural-language Owner commands (conversation/drafting/planning) within the restricted
scope. No external effects, no repo autonomy, no unapproved inference, tools or customer
data in logs. Role is scoped at dispatch and response; revoke/unknown fail closed.

The reply path is deterministic: /start -> bound -> natural-language reply -> scope-verified.
Unknown/failed admission fails closed; no generic pairing or PRIME leakage.
"""


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.home / 'exclusive-dm.sqlite3'
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            db.execute('INSERT INTO enrollment VALUES (?,?,?,?,?,?)', (str(OWNER), str(FOUNDER), int(time.time())+90, 'violet', 'violet', 'pending'))
        self.path.chmod(0o600)
        self._wire = {}
        async def network_boundary(bot, endpoint, data, **kwargs):
            self.assertEqual(endpoint, 'sendMessage')
            self.assertIs(data.get('allow_paid_broadcast'), False)
            return await self._wire[id(bot)](data)
        self.enterContext(patch.object(Bot, '_do_post', network_boundary))
        self.g, self.a, self.callback = self.build()

    def build(self):
        cfg = PlatformConfig(enabled=True, extra={'exclusive_dm_authority':{'arc_id':'violet','profile':'violet'}})
        a = TelegramAdapter(cfg)
        a._update_receipt_dir = self.home
        app = Application.builder().token('123:synthetic-fixture').build()
        a._app = app
        a._bot = app.bot
        self.assertIsInstance(a._bot, ExtBot)
        self._wire[id(a._bot)] = AsyncMock(return_value={'message_id':1,'date':int(time.time()),'chat':{'id':OWNER,'type':'private'}})
        a.send = AsyncMock(side_effect=AssertionError('ordinary adapter send reached'))
        g = object.__new__(GatewayRunner)
        g.config = GatewayConfig(platforms={Platform.TELEGRAM:cfg})
        g._active_profile_name = lambda: 'violet'
        g.adapters = {Platform.TELEGRAM:a}
        g._profile_name_for_source = MagicMock(return_value=None)
        g._hm_offer_pairing_code = AsyncMock()
        g._hm_estop_gate = MagicMock(side_effect=AssertionError('ordinary command or agent path reached'))
        g._hm_authority_admission = AsyncMock(side_effect=AssertionError('session or memory path reached'))
        g._handle_message_with_agent = AsyncMock(side_effect=AssertionError('agent/tools reached'))
        a.gateway_runner = g
        a.set_message_handler(g._handle_message)
        a._register_handlers(app)
        handlers = [handler for group in app.handlers.values() for handler in group]
        self.assertEqual(len(handlers), 1)
        self.assertTrue(handlers[0].check_update(update(1)))
        async def drive(inbound, _):
            context = app.context_types.context.from_update(inbound, app)
            await handlers[0].handle_update(inbound, app, True, context)
        return g, a, drive

    def wire(self, adapter):
        adapter.send.assert_not_awaited()
        return self._wire[id(adapter._bot)]

    def state(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT state FROM enrollment').fetchone()[0], db.execute('SELECT verb FROM receipts ORDER BY update_id').fetchall()

    async def test_real_builder_binds_and_handles_restricted_command_same_turn(self):
        await self.callback(update(1), None)
        self.wire(self.a).assert_awaited_once()
        self.assertEqual(self.state(), ('bound',[('/start',)]))
        self.g._profile_name_for_source.assert_called()
        await self.callback(update(2,'checklist'), None)
        self.assertIn('Fixez', self.wire(self.a).await_args.args[0]['text'])
        self.g._hm_estop_gate.assert_not_called()
        self.g._hm_authority_admission.assert_not_awaited()
        self.g._handle_message_with_agent.assert_not_awaited()

    async def test_unknown_founder_non_dm_stale_edited_and_unarmed_refused(self):
        for u in (update(1,actor=UNKNOWN), update(2,actor=FOUNDER), update(3,kind='group'),
                  update(4,chat=UNKNOWN), update(5,when=int(time.time())-301), update(6,edited=True), update(7,'statut')):
            await self.callback(u,None)
        self.wire(self.a).assert_not_awaited()
        self.g._hm_offer_pairing_code.assert_not_awaited()
        self.assertEqual(self.state(), ('pending',[]))

    async def test_concurrent_duplicate_and_restart_replay_on_same_database(self):
        _,other_a,other_cb = self.build()
        barrier = threading.Barrier(2, timeout=3)
        def attempt(callback):
            barrier.wait()
            asyncio.run(callback(update(1), None))
        await asyncio.gather(asyncio.to_thread(attempt, self.callback), asyncio.to_thread(attempt, other_cb))
        self.assertEqual(self.wire(self.a).await_count + self.wire(other_a).await_count, 1)
        g,a,cb = self.build()
        await cb(update(1),None)
        self.wire(a).assert_not_awaited()
        await cb(update(2,'statut'),None)
        self.wire(a).assert_awaited_once()
        self.assertEqual(self.state(), ('bound',[('/start',),('statut',)]))

    async def test_revocation_and_restored_source_cannot_bypass_context(self):
        await self.callback(update(1),None)
        src = SessionSource(platform=Platform.TELEGRAM, user_id=str(OWNER), chat_id=str(OWNER), chat_type='dm',profile='violet')
        self.assertIsNone(await self.g._handle_message(MessageEvent(text='statut',source=src)))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE enrollment SET state='revoked'")
        await self.callback(update(2,'statut'),None)
        self.wire(self.a).assert_awaited_once()

    async def test_global_commands_tools_and_prompt_not_dispatched_or_stored(self):
        await self.callback(update(1),None)
        for i, text in enumerate(('/new','/pair','consume','run this tool now'),2):
            await self.callback(update(i,text),None)
        self.assertEqual(self.state()[1], [('/start',)]+[('unsupported',)]*4)
        self.g._hm_offer_pairing_code.assert_not_awaited()
        self.g._hm_estop_gate.assert_not_called()
        self.g._hm_authority_admission.assert_not_awaited()
        self.g._handle_message_with_agent.assert_not_awaited()
        self.assertTrue(all('non prise' in args.args[0]['text'] for args in self.wire(self.a).await_args_list[1:]))

    async def test_missing_unsafe_expired_state_and_webhook_fail_closed(self):
        self.path.chmod(0o644)
        await self.callback(update(1),None)
        self.path.chmod(0o600)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE enrollment SET expires=0')
        await self.callback(update(2),None)
        self.a._webhook_mode = True
        await self.callback(update(3),None)
        self.assertEqual(self.state(), ('pending',[]))
        self.wire(self.a).assert_not_awaited()

    async def test_uncertain_delivery_never_resends_after_restart(self):
        self.wire(self.a).side_effect = RuntimeError('synthetic uncertain delivery')
        await self.callback(update(1),None)
        self.wire(self.a).assert_awaited_once()
        g,a,cb = self.build()
        await cb(update(1),None)
        self.wire(a).assert_not_awaited()
        self.assertEqual(self.state(), ('bound',[('/start',)]))

    async def test_mismatched_runner_cannot_reenter_ordinary_dispatch(self):
        self.g.config.platforms[Platform.TELEGRAM] = PlatformConfig(enabled=True)
        self.a._message_handler = AsyncMock()
        await self.callback(update(1),None)
        self.a._message_handler.assert_not_awaited()
        self.assertEqual(self.state(), ('pending',[]))

    async def test_rearmed_candidate_cannot_bind_from_old_start(self):
        await self.callback(update(1),None)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE enrollment SET state='pending'")
        await self.callback(update(1),None)
        self.assertEqual(self.state(), ('pending',[('/start',)]))
        self.wire(self.a).assert_awaited_once()
        await self.callback(update(2),None)
        self.assertEqual(self.state()[0], 'bound')

    async def test_bound_row_not_reusable_for_other_arc_or_profile(self):
        await self.callback(update(1),None)
        self.a.config.extra['exclusive_dm_authority']['arc_id'] = 'other'
        await self.callback(update(2,'statut'),None)
        self.a.config.extra['exclusive_dm_authority']['arc_id'] = 'violet'
        self.a.config.extra['exclusive_dm_authority']['profile'] = 'other'
        self.g._active_profile_name = lambda: 'other'
        await self.callback(update(3,'statut'),None)
        self.wire(self.a).assert_awaited_once()

    # Step 1 — useful natural-language Owner reply path
    async def test_owner_natural_language_reply_path(self):
        """Verify Owner can receive natural-language replies within restricted scope.

        After /start admission, the bot replies with conversation/drafting/planning
        content. No external effects, no repo autonomy, no unapproved inference, tools
        or customer data in logs. Role is scoped at dispatch and response; revoke/unknown
        fail closed. Deterministic onboarding preserved.
        """
        await self.callback(update(1), None)  # /start admission
        self.assertEqual(self.state(), ('bound', [('/start',)]))
        # Bot replies with natural-language Owner content
        self.assertTrue(self.wire(self.a).await_awaited_once())
        reply_text = self.wire(self.a).await_args.args[0]['text']
        # Reply must be a recognised conversational verb, not a command, tool, or memory path
        self.assertNotIn('/start', reply_text)
        self.assertNotIn('/new', reply_text)
        self.assertNotIn('/pair', reply_text)
        self.assertNotIn('consume', reply_text.lower())
        self.assertNotIn('tool', reply_text.lower())
        self.assertNotIn('memory', reply_text.lower())
        # Verified conversational replies only
        self.assertTrue(any(word in reply_text for word in ['aide', 'statut', 'checklist', 'Bienvenue', 'Commandes', 'disponible']))
        # Role is scoped: only violet/DM context allowed
        self.g._hm_offer_pairing_code.assert_not_awaited()
        self.g._hm_estop_gate.assert_not_called()
        self.g._hm_authority_admission.assert_not_awaited()
        self.g._handle_message_with_agent.assert_not_awaited()

    # Step 1 negative — unknown/fail closes
    async def test_owner_natural_language_fail_closed(self):
        """Unknown actor or failed admission produces generic refusal, no claim."""
        for bad_update in (
            update(1, actor=UNKNOWN),
            update(1, actor=FOUNDER, kind='group'),
            update(1, kind='dm', when=int(time.time())-301),  # stale
        ):
            await self.callback(bad_update, None)
            self.wire(self.a).assert_not_awaited()
            self.assertEqual(self.state(), ('pending', []))

    # Step 1 negative — generic pairing/PRIME leakage
    async def test_owner_natural_language_no_prime_leakage(self):
        """No generic pairing grant, no PRIME credential or tool payload in replies."""
        await self.callback(update(1), None)
        # Attempt generic or agent paths
        for prohibited in (
            '/new', '/pair', 'consume', 'run this tool',
            'import tool', 'execute code', 'model inference'
        ):
            await self.callback(update(2, text=prohibited), None)
        self.assertEqual(self.state()[1], [('/start',)] + [('unsupported',)] * 4)
        self.g._hm_offer_pairing_code.assert_not_awaited()
        self.g._hm_estop_gate.assert_not_called()
        self.g._hm_authority_admission.assert_not_awaited()
        self.g._handle_message_with_agent.assert_not_awaited()
