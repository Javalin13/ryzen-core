"""VIOLET dedicated private Telegram Owner lane, using native Hermes delivery."""
import datetime as dt
import hashlib
import os
import re
import sqlite3
import stat
import time
from pathlib import Path
from contextlib import closing

from gateway.authz_mixin import ExclusiveTelegramGrant
from gateway.config import Platform
from gateway.platforms.event import MessageEvent, MessageType


def opted_in(adapter):
    return 'exclusive_dm_authority' in adapter.config.extra


def _database(adapter):
    path = adapter._update_receipt_dir / 'exclusive-dm.sqlite3'
    parent = path.parent.lstat()
    entry = path.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or not stat.S_ISREG(entry.st_mode)
            or parent.st_uid != os.geteuid() or entry.st_uid != os.geteuid()
            or parent.st_mode & 0o077 or entry.st_mode & 0o077):
        raise PermissionError('private enrollment state required')
    return sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=10)


def _founder():
    value = (Path(os.environ['CREDENTIALS_DIRECTORY']) / 'tester.id').read_text().strip()
    if not value.isascii() or not value.isdecimal() or int(value) <= 0:
        raise PermissionError('invalid Founder credential')
    return value


def _config(adapter):
    cfg = adapter.config.extra.get('exclusive_dm_authority')
    if cfg != {'arc_id': 'violet', 'profile': 'violet'}:
        raise PermissionError('unexpected ARC/profile')
    runner = adapter.gateway_runner
    if (runner is None or not runner._uses_exclusive_telegram_dm_authority()
            or runner._config_extra(Platform.TELEGRAM).get('exclusive_dm_authority') != cfg
            or runner._active_profile_name() != cfg['profile']
            or getattr(runner.config, 'multiplex_profiles', False)
            or runner._authorization_adapter(Platform.TELEGRAM, None) is not adapter):
        raise PermissionError('invalid transport ownership')
    return cfg


def _bound(db, actor, founder, cfg):
    return bool(actor != founder and db.execute(
        "SELECT 1 FROM enrollment WHERE slot=1 AND actor=? AND founder=? AND arc_id=? AND profile=? AND state='bound'",
        (actor, founder, cfg['arc_id'], cfg['profile'])).fetchone())


def _claim(db, actor, founder, cfg, token, update_id):
    """Atomic claim. No public first-sender enrollment or caller-supplied identity."""
    if actor == founder or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        return False
    digest = hashlib.sha256(token.encode('ascii')).hexdigest()
    with db:
        db.execute('BEGIN IMMEDIATE')
        # No implicit reassignments, including revoked/pending legacy enrollments.
        if db.execute('SELECT 1 FROM enrollment').fetchone():
            return False
        changed = db.execute(
            "UPDATE owner_invitation SET consumed=1 WHERE slot=1 AND digest=? AND expires>? AND consumed=0",
            (digest, int(time.time()))).rowcount
        if changed != 1:
            return False
        db.execute("INSERT INTO enrollment(slot,actor,founder,expires,arc_id,profile,state) VALUES(1,?,?,?,?,?,'bound')",
                   (actor, founder, int(time.time()), cfg['arc_id'], cfg['profile']))
        db.execute('INSERT INTO claims VALUES (?,?,?)', (cfg['arc_id'], cfg['profile'], update_id))
    return True


def authorize(adapter, source, *, allow_claim=False):
    """Recheck persisted Owner grant across native tasks and verified FIFO restoration.
    Native Hermes restores its verified transport reference for durable admissions.
    No enrollment is performed by reconstructed events or model/tool input.
    """
    try:
        cfg = _config(adapter)
        ref = getattr(source, '_transport_adapter_ref', None)
        actor = source.user_id
        if (not callable(ref) or ref() is not adapter
                or source.platform != Platform.TELEGRAM or source.profile is not None
                or source.chat_type != 'dm' or getattr(source, 'is_bot', False)
                or getattr(source, 'profile_route_rejected', False)
                or not isinstance(actor, str) or not actor.isascii() or not actor.isdecimal()
                or source.chat_id != actor):
            return None
        with closing(_database(adapter)) as db:
            if _bound(db, actor, _founder(), cfg):
                return ExclusiveTelegramGrant(cfg['arc_id'], cfg['profile'], actor, actor, 'owner')
    except Exception:
        return None
    return None


async def handle_update(adapter, update):
    """Only genuine private Telegram messages may enter the native Hermes pipeline."""
    from telegram import Update
    if type(update) is not Update or adapter._webhook_mode or adapter._bot is None:
        return
    if os.environ.get('VIOLET_INFERENCE_MODE') != 'production':
        return
    msg = update.message
    if msg is None:
        return
    from .video_intake import has_video
    actor = msg.from_user
    if (actor is None or actor.is_bot or msg.chat.type != 'private' or msg.chat.id != actor.id
            or msg.sender_chat is not None or msg.via_bot is not None or msg.is_automatic_forward
            or msg.is_topic_message or msg.business_connection_id is not None
            or (msg.voice is None and not has_video(msg)
                and (type(msg.text) is not str or not msg.text.strip()))
            or type(update.update_id) is not int or update.update_id < 0):
        return
    cfg = _config(adapter)
    founder = _founder()
    sender = str(actor.id)
    if sender == founder:
        from .message_receipt import acknowledge
        await acknowledge(adapter, msg)
        from .founder_conversation import enqueue
        if has_video(msg):
            from .founder_conversation import enqueue_video
            await enqueue_video(adapter, msg)
        elif msg.voice is not None:
            from .voice_intake import transcribe
            transcript = await transcribe(adapter, msg)
            if transcript is not None:
                enqueue(adapter, msg, text_override=transcript)
        else:
            enqueue(adapter, msg)
        return  # Separate native Hermes Founder profile; never the Owner session.
    text = msg.text or ''
    is_start = text == '/start' or text.startswith('/start ')
    # A forwarded /start payload cannot claim an invitation.
    if is_start and getattr(msg, 'forward_origin', None) is not None:
        return
    with closing(_database(adapter)) as db:
        bound = _bound(db, sender, founder, cfg)
        if not bound:
            if msg.voice is not None or has_video(msg) or not text.startswith('/start '):
                return
            if not _claim(db, sender, founder, cfg, text[7:].strip(), update.update_id):
                return
    source = adapter.build_source(chat_id=str(msg.chat.id), chat_type='dm', user_id=sender,
                                  message_id=str(msg.message_id))
    if source.profile not in (None, cfg['profile']) or source.profile_route_rejected:
        return
    source.profile = None
    if not authorize(adapter, source):
        return
    from .message_receipt import acknowledge
    await acknowledge(adapter, msg)
    if has_video(msg):
        from .video_intake import analyze
        observations = await analyze(adapter, msg, owner=True)
        if observations is None or not authorize(adapter, source):
            return
        text = observations
    elif msg.voice is not None:
        from .voice_intake import transcribe
        transcript = await transcribe(adapter, msg)
        if transcript is None or not authorize(adapter, source):
            return
        text = transcript
    if is_start:
        # Never feed the invitation secret or raw /start payload into the model or transcript.
        text = ('Begin mijn kennismaking als geverifieerde Owner van VIOLET. '
                'Stel jezelf natuurlijk voor in het Nederlands en vraag waarmee je mij vandaag kunt helpen.')
    event = MessageEvent(text=text, message_type=MessageType.TEXT, source=source,
                         message_id=str(msg.message_id), platform_update_id=update.update_id)
    # Native Hermes owns queueing, model execution, sessions, and delivery. No canned reply filter.
    # Chat content is not an administrative gateway command or a credential entry channel.
    event.allow_gateway_control = False
    await adapter.handle_message(event)


def dispatch(adapter, event):
    # Legacy method retained only for compatibility; no access through the old command lane.
    return None
