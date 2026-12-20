"""Host-owned AutoBridge producer; candidate for the existing Hermes watcher.

No new scheduler, simulated Founder event, or fallback delivery. A root-reviewed
two-directive qualification policy is required; this module never creates or arms it.
"""
import asyncio
import json
import logging
import os
from pathlib import Path
import re
import stat
import time
from dataclasses import dataclass, replace

from autobridge_manual_host import CONTROL, _root_file, open_claims
from autobridge_native_ingress import (observe_master_wake, QualificationPlan,
                                        QualificationAcceptance, EvidenceAdjudication,
                                        SignedQualificationPlan)
from autobridge_wake import ConsumeWake
from autobridge_hermes_route import HermesRouteBinding, StagedWake

POLICY = CONTROL / 'autowake-canary.json'
LAUNCH_HOME = Path('/home/prime/.hermes')
INTERVAL = 60.0
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CanaryPolicy:
    blob: str
    route: str
    session: str
    runtime_epoch: str
    stop_epoch: int
    native_epoch: int
    qualification: QualificationPlan | None = None
    acceptances: tuple = ()
    adjudications: tuple = ()


def read_policy():
    """Missing file is disabled. Invalid or insecure file is a refusal."""
    parent = POLICY.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022:
        raise PermissionError('untrusted control directory')
    try:
        fd = os.open(POLICY, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise PermissionError('untrusted automatic policy')
        raw = stream.read(4097)
    return parse_policy(raw)


def parse_policy(raw):
    """Strict format validation; only read_policy authenticates the file owner."""
    if len(raw) > 4096:
        raise ValueError('oversized automatic policy')
    def unique(pairs):
        data = {}
        for k, v in pairs:
            if k in data:
                raise ValueError('duplicate automatic policy key')
            data[k] = v
        return data
    data = json.loads(raw, object_pairs_hook=unique)
    keys = {'enabled','scope','blob','route','session','runtime_epoch','stop_epoch','native_epoch',
            'qualification','acceptances'}
    if not isinstance(data, dict) or set(data) not in (keys, keys | {'recovery_from'}, keys | {'recovery_from','amended_b','adjudications'}, keys | {'lux_key_id'}):
        raise ValueError('invalid automatic policy fields')
    if data['enabled'] is not True:
        return None
    signed='lux_key_id' in data
    if data['scope'] != ('reviewed-signed-read-only-canary' if signed else 'reviewed-read-only-canary'):
        raise PermissionError('automatic scope not approved')
    if signed:
        from lux_native_handoff import KEY_ID
        if data['lux_key_id']!=KEY_ID or data['acceptances']!=[]:
            raise PermissionError('exact LUX signing authority and no unsigned decisions required')
        if not isinstance(data['runtime_epoch'],str) or not re.fullmatch(r'0|[1-9][0-9]{0,15}',data['runtime_epoch']):
            raise ValueError('signed policy runtime epoch differs')
    if not isinstance(data['blob'], str) or not re.fullmatch(r'[0-9a-f]{40}', data['blob']):
        raise ValueError('exact reviewed directive required')
    if any(not isinstance(data[k], str) or not 0 < len(data[k]) <= 512
           or any(ord(c) < 32 for c in data[k]) for k in ('route','session','runtime_epoch')):
        raise ValueError('invalid route binding')
    if any(type(data[k]) is not int or data[k] < 0 for k in ('stop_epoch','native_epoch')):
        raise ValueError('invalid stop epoch')
    program = data['qualification']
    if not isinstance(program, list) or len(program) != 2 or any(
            not isinstance(c, dict) or set(c) != {'blob','active_digest'} for c in program):
        raise ValueError('invalid two-cycle plan')
    predecessor = None
    if 'recovery_from' in data:
        prior = data['recovery_from']
        if not isinstance(prior, dict) or set(prior) != {'plan_id','receipt'}:
            raise ValueError('invalid recovery authorization')
        predecessor = (prior['plan_id'], prior['receipt'])
    amended = None
    if 'amended_b' in data:
        value=data['amended_b']
        if not isinstance(value,dict) or set(value)!={'blob','active_digest'}:
            raise ValueError('invalid amended B')
        amended=(value['blob'],value['active_digest'])
    cycles=tuple((c['blob'],c['active_digest']) for c in program)
    plan=(SignedQualificationPlan(cycles,key_id=data['lux_key_id']) if signed else
          QualificationPlan(cycles, predecessor, amended))
    if data['blob'] != plan.cycles[0][0]:
        raise PermissionError('policy anchor must match first reviewed directive')
    approvals = data['acceptances']
    fields = {'cycle','base','blob','digest','receipt','decision'}
    if not isinstance(approvals, list) or len(approvals) > 2 or any(
            not isinstance(a, dict) or set(a) != fields for a in approvals):
        raise ValueError('invalid independent decisions')
    decisions = tuple(QualificationAcceptance(**a) for a in approvals)
    if len({a.digest for a in decisions}) != len(decisions):
        raise ValueError('duplicate independent decision')
    adjudications=()
    if amended is not None:
        values=data['adjudications']
        if decisions or not isinstance(values,list) or not 1<=len(values)<=2 or any(
                not isinstance(a,dict) or set(a)!=fields|{'evidence_sha256'} for a in values):
            raise ValueError('invalid evidence adjudications')
        adjudications=tuple(EvidenceAdjudication(**a) for a in values)
        if len({a.digest for a in adjudications})!=len(adjudications):
            raise ValueError('duplicate evidence adjudication')
    return CanaryPolicy(*(data[k] for k in ('blob','route','session','runtime_epoch','stop_epoch','native_epoch')),
                        qualification=plan, acceptances=decisions, adjudications=adjudications)


def route_identity(source):
    return (getattr(source, 'profile', None), getattr(getattr(source, 'platform', None), 'value', None),
            str(source.chat_id), str(source.user_id), getattr(source, 'chat_type', None),
            getattr(source, 'thread_id', None), getattr(source, 'is_bot', False))


def bound_route(runner, policy):
    from agent.estop import check_paused
    from gateway.session_authorities import active_authority
    from gateway.session_automation import committed_route_envelope
    from gateway.session_envelope import restore_native_source
    authority = active_authority(runner)
    if (authority is None or authority is not getattr(runner, 'session_authority', None)
            or Path(str(authority.profile_id)).resolve() != LAUNCH_HOME
            or str(authority.epoch) != policy.runtime_epoch
            or not runner._running or runner._draining or runner._external_drain_active
            or getattr(authority, 'retiring', False) or check_paused('autowake', logger)):
        return None
    if (runner._route_stop_epoch(policy.route) != policy.stop_epoch
            or authority.route_epoch(policy.route) != policy.native_epoch
            or runner._is_session_running(policy.route)):
        return None
    entry = runner.session_store.lookup_by_session_key(policy.route)
    if entry is None or entry.session_id != policy.session:
        return None
    founder = _root_file(CONTROL / 'founder.id')
    human = committed_route_envelope(authority, entry, human_only=True, user_id=founder)
    latest = committed_route_envelope(authority, entry)
    if not founder or human is None or latest is None:
        return None
    source = restore_native_source({'native_text_v1': human}, runner)
    borrowed = restore_native_source({'native_text_v1': latest}, runner)
    identity = route_identity(source)
    if (identity != route_identity(borrowed)
            or identity[1:5] != ('telegram', founder, founder, 'dm')
            or identity[5] not in (None, '') or identity[6]
            or runner._session_key_for_source(source) != policy.route
            or not runner._is_user_authorized_for_source(source)
            or not runner._is_user_authorized_for_source(borrowed)):
        return None
    adapter = runner._delivery_adapter_for(source)
    if adapter is None or getattr(adapter, 'gateway_runner', None) is not runner:
        return None
    return authority, adapter, source


async def consume_signed(runner,configured,claims,repo):
    """Existing Hermes tick, one exact signed slot; no dispatch on this tick.

    Network observation is outside SQLite. The commit and both local guard
    checks run synchronously on the Hermes event-loop owner (no await between
    guards and commit); later dispatch rechecks current native authority.
    """
    from lux_native_handoff import read_root_bundle,read_envelope,route_hash
    from master_alignment_guard import capture
    plan=configured.qualification
    pending=await asyncio.to_thread(claims.pending_signed_slot,plan)
    if pending is None:return 'qualification_acceptance_pending'
    ordinal,mission,receipt=pending
    route=bound_route(runner,configured)
    if route is None:return 'route_unavailable'
    authority,adapter,source=route
    bundle=read_root_bundle(plan.identity,ordinal,plan.key_id)
    if bundle is None:return 'lux_root_grant_pending'
    envelope=read_envelope(plan.identity,ordinal)
    if envelope is None:return 'lux_signed_decision_pending'
    s=bundle.snapshot
    if ((s.cycle,s.base,s.blob,s.digest,s.receipt)!=(mission.cycle,mission.base,mission.blob,mission.digest,receipt)
            or s.route_sha256!=route_hash(configured)
            or (s.runtime_epoch,s.stop_epoch,s.native_epoch)!=(int(configured.runtime_epoch),configured.stop_epoch,configured.native_epoch)):
        raise PermissionError('root-reviewed claim or route differs')
    observed=await asyncio.to_thread(capture,repo)
    if (observed.head!=receipt or dict(observed.blobs).get('TO_PRIME.md')!=mission.blob
            or dict(observed.blobs).get('FROM_PRIME.md')!=bundle.receipt_blob):
        raise PermissionError('canonical receipt or instruction changed')

    def review_current(i,m,r):
        if (i,m,r)!=pending or read_policy()!=configured:
            raise PermissionError('signed policy or claim changed')
        current=bound_route(runner,configured)
        if (current is None or current[0] is not authority or current[1] is not adapter
                or route_identity(current[2])!=route_identity(source)):
            raise PermissionError('native authority changed')
        fresh=read_root_bundle(plan.identity,ordinal,plan.key_id)
        if fresh!=bundle or read_envelope(plan.identity,ordinal)!=envelope:
            raise PermissionError('trusted grant or signed handoff changed')
        return fresh.snapshot,fresh.grant,fresh.public

    # Deliberately no to_thread here: route/stop checks are event-loop owned.
    accepted=claims.accept_signed_qualification(plan,envelope,review_current=review_current)
    return 'lux_signed_decision_accepted' if accepted else 'lux_signed_decision_rejected'


async def tick(runner):
    import dispatch_freshness as dispatcher
    # A missing policy is disabled, without any Git or SQLite access.
    configured = read_policy()
    if configured is None:
        return 'disabled'
    plan = configured.qualification
    if not isinstance(plan, QualificationPlan):
        return 'qualification_required'
    if isinstance(plan,SignedQualificationPlan):
        from lux_native_handoff import check_host_boundary
        check_host_boundary(plan.key_id)
    claims = await asyncio.to_thread(open_claims)
    # Only root-owned reviewed host policy can convey an independent decision.
    # Neither a model-produced receipt nor a successful local classification is an ACK.
    for decision in configured.acceptances:
        await asyncio.to_thread(claims.accept_qualification, plan, decision)
    for decision in configured.adjudications:
        await asyncio.to_thread(claims.adjudicate, plan, decision)
    phase, ordinal = await asyncio.to_thread(claims.qualification_status, plan)
    active = await asyncio.to_thread(claims.active_mission)
    if active is not None:
        mission, state = active
        if not await asyncio.to_thread(claims.owns_qualification, plan, mission):
            return 'reconciliation_required'  # never close a manual/legacy mission via auto
        if state != 'dispatched':
            return 'reconciliation_required'
        receipt = await asyncio.to_thread(claims.reconcile_remote_receipt, mission, dispatcher.REPO)
        # Exact receipt closes transport but cannot independently accept a cycle.
        return 'receipt_verified_sync_pending' if receipt is not None else 'receipt_pending'
    if phase == 'complete': return 'qualification_complete'
    if phase == 'failed': return 'qualification_halted'
    if phase != 'ready':
        if isinstance(plan,SignedQualificationPlan):
            return await consume_signed(runner,configured,claims,dispatcher.REPO)
        return 'qualification_acceptance_pending'
    policy = replace(configured, blob=plan.at(ordinal)[0])
    route = bound_route(runner, policy)
    if route is None:
        return 'route_unavailable'
    authority, adapter, source = route
    # A canonical Git observation, not an external payload or synthetic command.
    wake, _, _ = await asyncio.to_thread(observe_master_wake, dispatcher.REPO, None,
        authenticated=True, approved_blob=policy.blob, extract_active=dispatcher.active_task_bytes)

    def authorized():
        if read_policy() != configured:
            return False
        current = bound_route(runner, policy)
        return (current is not None and current[0] is authority and current[1] is adapter
                and route_identity(current[2]) == route_identity(source))

    async def stage(mission):
        if not authorized():
            return None
        prompt = await asyncio.to_thread(dispatcher.stage_pinned, mission,
                                         approved_blob=policy.blob, automatic=True)
        if not authorized():
            # Staging already had a side effect; retain uncertain slot, not a clean denial.
            raise RuntimeError('authorization changed after staging')
        expected = 'Reviewed AutoBridge wake. '+mission.cycle+' '+mission.base
        if not isinstance(prompt, str) or prompt.splitlines()[0] != expected:
            raise ValueError('automatic staging origin or identity mismatch')
        return StagedWake(mission.cycle, mission.base, mission.blob, mission.digest, prompt)

    async def reauthorize(mission):
        return mission.blob == policy.blob and authorized()

    if not authorized():
        return 'authorization_changed'
    def commit_guard(mission):
        # Runs at the native writer gate. No Git/network/SQLite reads here.
        # The native authority already gates its runtime and queued admission.
        from agent.estop import check_paused
        return (mission.blob == policy.blob and read_policy() == configured
                and runner._running and not runner._draining and not runner._external_drain_active
                and getattr(runner, 'session_authority', None) is authority
                and not getattr(authority, 'retiring', False)
                and str(authority.epoch) == policy.runtime_epoch
                and runner._route_stop_epoch(policy.route) == policy.stop_epoch
                and authority.route_epoch(policy.route) == policy.native_epoch
                and runner._session_key_for_source(source) == policy.route
                and runner._is_user_authorized_for_source(source)
                and not check_paused('autowake-commit', logger))

    binding = HermesRouteBinding(runner=runner, adapter=adapter, source=source, stage=stage,
                                 commit_guard=commit_guard)
    return await binding.admit_canonical(claims, dispatcher.REPO, wake, '',
        authenticated=True, approved_blob=policy.blob, extract_active=dispatcher.active_task_bytes,
        reauthorize=reauthorize, qualification=plan)


async def _guarded_tick(runner):
    try:
        result = await tick(runner)
        if result not in ('disabled','receipt_pending','no_new_admission','route_unavailable'):
            logger.info('RYZ3N AutoBridge: %s', result)
    except Exception as exc:
        # Never log policy data, route IDs, prompts, or exception messages.
        logger.warning('RYZ3N AutoBridge tick refused: %s', type(exc).__name__)


def schedule_tick(runner):
    """Call from the existing launch-profile Hermes loop watcher, at most once/minute."""
    if not os.path.lexists(POLICY):
        return
    if not runner._running or runner._draining or runner._external_drain_active:
        return
    tasks = getattr(runner, '_background_tasks', None)
    if not isinstance(tasks, set):
        return  # no untracked task
    previous = getattr(runner, '_ryz3n_auto_tick', None)
    now = time.monotonic()
    if previous is not None and not previous.done():
        return
    if now < getattr(runner, '_ryz3n_auto_due', 0):
        return
    runner._ryz3n_auto_due = now + INTERVAL
    task = asyncio.create_task(_guarded_tick(runner))
    runner._ryz3n_auto_tick = task
    tasks.add(task)
    task.add_done_callback(tasks.discard)
