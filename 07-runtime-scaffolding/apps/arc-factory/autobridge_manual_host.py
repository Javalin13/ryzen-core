"""Review-only binding of the existing authenticated manual Consume path.

Install only with the reviewed dispatcher and canonical claim modules under the
protected control directory. No model tool, producer registration or policy
activation here. The service UID owns state, not a hostile-code security boundary.
"""
import asyncio
import os
from pathlib import Path
import re
import stat

from autobridge_native_ingress import NativeWakeClaims, observe_master_wake

CONTROL = Path('/opt/ryz3n-prime-control')
POLICY = CONTROL / 'manual_consume.blob'
LAUNCH_HOME = Path('/home/prime/.hermes')
STATE = LAUNCH_HOME / 'ryz3n-autobridge'
DB = STATE / 'master-claims.sqlite3'
BLOCKED = 'BLOCKED: shared manual mission unavailable; reconcile before retry.'


def _root_file(path):
    parent = path.parent.lstat()
    st = path.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022
            or not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022):
        raise PermissionError('untrusted host policy')
    with path.open('rb') as stream:
        raw = stream.read(129)
    if len(raw) > 128:
        raise ValueError('oversized host policy')
    return raw.decode('ascii').strip()


def approved_blob():
    value = _root_file(POLICY)
    if not re.fullmatch(r'[0-9a-f]{40}', value):
        raise PermissionError('exact manual authorization required')
    return value


def open_claims():
    st = STATE.lstat()  # provision explicitly; do not create or migrate state implicitly
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise PermissionError('private shared state required')
    if not os.path.lexists(DB):
        raise PermissionError('shared database must be explicitly provisioned')
    for path in (DB, Path(str(DB)+'-journal'), Path(str(DB)+'-wal'), Path(str(DB)+'-shm')):
        if os.path.lexists(path):
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise PermissionError('untrusted claim database')
    return NativeWakeClaims(DB)


def eligible(runner, event, source, authority, key, epoch, native_epoch, active_authority):
    # The original gateway has already admitted/authenticated the external event.
    founder = _root_file(CONTROL / 'founder.id')
    return (bool(founder) and str(source.user_id) == founder == str(source.chat_id)
            and getattr(getattr(source, 'platform', None), 'value', None) == 'telegram'
            and getattr(source, 'chat_type', None) == 'dm' and not getattr(source, 'is_bot', False)
            and not getattr(event, '_fifo_only', False)
            and runner._is_user_authorized_for_source(source)
            and active_authority(runner) is authority
            and getattr(runner, 'session_authority', None) is authority
            and Path(str(authority.profile_id)).resolve() == LAUNCH_HOME
            and runner._session_key_for_source(source) == key
            and runner._route_stop_epoch(key) == epoch and authority.route_epoch(key) == native_epoch
            and not runner._is_session_running(key) and not runner._draining
            and not runner._external_drain_active
            and runner._hm_estop_gate(event, source, False) is None)


def reserve_and_stage(dispatcher, claims, blob):
    # Reuse the canonical Git observation and exact installed parser.
    mission = claims.reserve_canonical(dispatcher.REPO, None, '', authenticated=True,
                                       approved_blob=blob, extract_active=dispatcher.active_task_bytes)
    if mission is None or not claims.begin_staging(mission):
        return None
    prompt = dispatcher.stage_pinned(mission, approved_blob=blob)
    expected = 'Founder authenticated Consume. '+mission.cycle+' '+mission.base
    if not isinstance(prompt, str) or not prompt or len(prompt) > 25000 or prompt.splitlines()[0] != expected:
        raise ValueError('invalid staged prompt')
    return mission, prompt


def current_claim(dispatcher, mission, blob):
    if approved_blob() != blob:
        return False
    _, current, _ = observe_master_wake(dispatcher.REPO, None, authenticated=True,
                                        approved_blob=blob, extract_active=dispatcher.active_task_bytes)
    return (current.commit, current.blob, current.active_digest) == (mission.base, mission.blob, mission.digest)


async def manual_consume(runner, event, source):
    """Called exclusively by the authenticated, noninternal manual gateway branch.

    Never fall through to legacy execution. Native _on_commit denotes a queued
    row, not necessarily a novel admission; only an exact verified bridge receipt
    can close the claim. A cancellation or unknown state requires reconciliation.
    """
    import dispatch_freshness as dispatcher
    from gateway.session_authorities import active_authority
    from gateway.session_ingress import executing_admission
    original = event.text
    if (executing_admission.get() or getattr(event, '_on_commit', None) is not None
            or getattr(event, '_ryz3n_commit_guard', None) is not None):
        return BLOCKED
    dispatch_started = False
    try:
        key = runner._session_key_for_source(source)
        authority = active_authority(runner)
        if authority is None:
            return BLOCKED
        epoch = runner._route_stop_epoch(key)
        native_epoch = authority.route_epoch(key)
        def permitted():
            return eligible(runner, event, source, authority, key, epoch, native_epoch, active_authority)
        if not permitted() or original.strip().casefold() != 'consume':
            return BLOCKED
        blob = approved_blob()
        claims = await asyncio.to_thread(open_claims)
        staged = await asyncio.to_thread(reserve_and_stage, dispatcher, claims, blob)
        if staged is None:
            return BLOCKED
        mission, prompt = staged
        if not permitted():
            return BLOCKED
        event.text = prompt
        # Preserve the actual installed pending-intercept path before native admission.
        reply = await runner._hm_pending_reply_intercepts(event, source, key)
        if reply is not None:
            return reply  # staging retained; no implicit replay
        if not await asyncio.to_thread(current_claim, dispatcher, mission, blob):
            return BLOCKED
        if not permitted() or approved_blob() != blob:
            return BLOCKED
        if not claims.begin_pinned(mission):
            return BLOCKED
        dispatch_started = True
        queued = False
        def on_commit():
            nonlocal queued
            # Existing Hermes SessionAuthority._admitted calls this after its queued-row write.
            # Never throw into the native commit path; uncertain state stays blocked.
            try:
                if getattr(event, '_gateway_accepted', False) is True and event.text == prompt:
                    queued = queued or claims.mark_dispatched(mission.digest)
            except Exception:
                queued = False
        def commit_guard():
            # Native worker gate, after capture; no remote reads or writes.
            from agent.estop import is_engaged
            return (event.text == prompt and approved_blob() == blob
                    and getattr(runner, 'session_authority', None) is authority
                    and not getattr(authority, 'retiring', False)
                    and runner._route_stop_epoch(key) == epoch and authority.route_epoch(key) == native_epoch
                    and runner._session_key_for_source(source) == key
                    and runner._is_user_authorized_for_source(source)
                    and not runner._draining and not runner._external_drain_active
                    and not is_engaged())
        event._ryz3n_commit_guard = commit_guard
        event._on_commit = on_commit
        try:
            owned, _ = await runner._hm_authority_admission(event, source, key, False)
        finally:
            event._on_commit = None
            event._ryz3n_commit_guard = None
        if owned is not True or not queued:
            return BLOCKED
        receipt = await asyncio.to_thread(claims.reconcile_remote_receipt, mission, dispatcher.REPO)
        if receipt is None:
            return BLOCKED
        prefix = 'BLOCKED' if receipt.reported_disposition == 'BLOCKED' else 'AMBER'
        freshness = 'Current instruction.' if receipt.current_instruction else 'Historical receipt; instruction superseded.'
        return (prefix+': reported '+receipt.reported_disposition+'; receipt verified on remote main '
                +receipt.observed_main[:12]+'. '+freshness+' LUX review required. Sync')
    except Exception:
        return BLOCKED
    finally:
        if not dispatch_started:
            event.text = original
