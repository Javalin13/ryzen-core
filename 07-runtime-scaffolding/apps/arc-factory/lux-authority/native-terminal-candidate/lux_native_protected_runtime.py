"""Qualification-only integration shim for staged Hermes source.

No installer, production bootstrap, environment activation, grant, wake,
credential access or arbitrary command execution. A separately reviewed
protected runtime must bind the configuration and authenticate/process-
isolate its native turn and dispatcher. If the context is absent (including
a thread/process handoff that loses it), every staged hook refuses.
Never install these hooks into ordinary PRIME's writable runtime.
"""
from contextlib import closing, contextmanager
from copy import deepcopy
from contextvars import ContextVar
from dataclasses import dataclass, field
import os
from pathlib import Path
import sqlite3
import stat
from threading import Lock
from urllib.parse import quote

from lux_native_capture_gate import SlotReview, claimed_turn, record_enqueued, record_claimed
from lux_native_dispatch_boundary import DispatchScope, DispatchIds, check_entry, dispatch_once
from lux_native_examiner import need


@dataclass(frozen=True)
class RuntimeConfiguration:
    slot: SlotReview
    native_db: Path
    capture_db: Path


@dataclass
class ActiveClaim:
    turn: object
    record: object = None
    scope: object = None
    ids: object = None
    closed: bool = False
    route_entered: bool = False
    model_entered: bool = False
    batch_entered: bool = False
    lock: object = field(default_factory=Lock, repr=False)


@dataclass
class RegistryBudget:
    ids: DispatchIds
    command: str
    terminal_entered: bool = False
    plan_seen: bool = False
    foreground_entered: bool = False
    closed: bool = False
    lock: object = field(default_factory=Lock, repr=False)


_configuration = None
_claim = ContextVar("lux_qualification_claim", default=None)
_budget = ContextVar("lux_qualification_registry_budget", default=None)


def _path(path):
    need(isinstance(path, Path) and path.is_absolute(), "absolute protected DB path required")
    try:
        info, parent = path.lstat(), path.parent.lstat()
    except OSError:
        need(False, "protected DB unavailable")
    need(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
         and not info.st_mode & 0o077 and stat.S_ISDIR(parent.st_mode)
         and parent.st_uid in (0, os.geteuid()) and not parent.st_mode & 0o022,
         "protected DB file or parent boundary differs")
    return path


def configure(config):
    """Trusted bootstrap only. No ordinary PRIME or model-facing caller.

    This only checks the immediate file/parent boundary; full path, process,
    code, executor and alternate-tool isolation are independent requirements.
    """
    global _configuration
    need(_configuration is None and isinstance(config, RuntimeConfiguration)
         and isinstance(config.slot, SlotReview), "protected qualification already bound or invalid")
    native, capture = _path(config.native_db), _path(config.capture_db)
    need(native != capture and not os.path.samefile(native, capture),
         "native and capture databases must be distinct")
    _configuration = config


def _config():
    need(isinstance(_configuration, RuntimeConfiguration), "protected qualification not configured")
    return _configuration


@contextmanager
def _native_db(config):
    path = _path(config.native_db)
    with closing(sqlite3.connect("file:" + quote(str(path), safe="/") + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        yield db


@contextmanager
def _capture_db(config):
    path = _path(config.capture_db)
    with closing(sqlite3.connect("file:" + quote(str(path), safe="/") + "?mode=rw", uri=True)) as db:
        db.execute("PRAGMA synchronous=FULL")
        yield db


def capture_queue(record, *, created):
    config = _config()
    with _native_db(config) as native, _capture_db(config) as capture:
        record_enqueued(capture, native, config.slot, record=record, created=created)


def capture_claim(record):
    config = _config()
    with _native_db(config) as native, _capture_db(config) as capture:
        record_claimed(capture, native, config.slot, record=record)


@contextmanager
def claimed_turn_scope(record):
    config = _config()
    need(_claim.get() is None, "nested qualification claim refused")
    with _native_db(config) as native, _capture_db(config) as capture:
        turn = claimed_turn(capture, native, config.slot, record=record)
    active = ActiveClaim(turn, record=deepcopy(record))
    token = _claim.set(active)
    try:
        yield
    finally:
        # Context copies share this object; reset alone does not revoke them.
        with active.lock:
            active.closed = True
        _claim.reset(token)


def _active_claim():
    claim = _claim.get()
    need(isinstance(claim, ActiveClaim), "protected native claim context absent")
    with claim.lock:
        need(not claim.closed, "protected native claim context closed")
    return claim


def protected_gateway_model_route(session_id):
    """One direct gateway turn; never proxy or recursive follow-up."""
    _config()
    active = _active_claim()
    with active.lock:
        need(not active.closed and not active.route_entered
             and session_id == active.turn.session, "protected gateway model route differs or repeated")
        active.route_entered = True


def protected_model_entry(session_id):
    """In the native agent worker BEFORE approvals, prelude or model I/O."""
    _config()
    active = _active_claim()
    with active.lock:
        need(not active.closed and active.route_entered and not active.model_entered
             and session_id == active.turn.session, "protected model launch differs or repeated")
        active.model_entered = True


def protected_single_batch(tool_calls):
    """Only one sequential native tool batch of exactly one call."""
    _config()
    active = _active_claim()
    with active.lock:
        need(not active.closed and active.model_entered and not active.batch_entered
             and isinstance(tool_calls, (list, tuple)) and len(tool_calls) == 1,
             "protected one-call sequential batch differs or repeated")
        active.batch_entered = True


def refuse_concurrent_tool_batch():
    _config()
    _active_claim()
    need(False, "qualification runtime refuses concurrent or prepared alternate dispatch")


def refuse_followup_turn():
    _config()
    _active_claim()
    need(False, "qualification runtime refuses a queued follow-up turn")


def _verify_claim_snapshot(config, active, native, capture):
    need(native.execute("SELECT epoch FROM runtime_epoch WHERE singleton=1").fetchall()
         == [(config.slot.epoch,)], "current native authority epoch differs")
    observed = claimed_turn(capture, native, config.slot, record=active.record)
    need(observed == active.turn, "current durable native claim differs")


def _revalidate_native_claim(config, active):
    with _native_db(config) as native, _capture_db(config) as capture:
        capture.execute("PRAGMA query_only=ON")
        capture.execute("BEGIN")
        _verify_claim_snapshot(config, active, native, capture)


def rehearse_claim_fence_negatives():
    """Only snapshots of isolated qualification DBs are mutated."""
    from lux_native_examiner import EvidenceRefused
    config, active = _config(), _active_claim()
    _revalidate_native_claim(config, active)
    print("CURRENT_DURABLE_NATIVE_CLAIM=PASS")

    cases = (
        ("AUTHORITY_EPOCH", "native",
         "UPDATE runtime_epoch SET epoch=epoch+1 WHERE singleton=1", ()),
        ("ADMISSION_EPOCH", "native",
         "UPDATE session_admissions SET owner_epoch=owner_epoch+1 WHERE admission_id=?",
         (active.turn.admission_id,)),
        ("ADMISSION_GENERATION", "native",
         "UPDATE session_admissions SET generation=generation+1 WHERE admission_id=?",
         (active.turn.admission_id,)),
        ("SESSION_GENERATION", "native",
         "UPDATE sessions SET runtime_generation=runtime_generation+1 WHERE id=?",
         (active.turn.session,)),
        ("TERMINAL_ADMISSION", "native",
         "UPDATE session_admissions SET status='terminal',outcome='interrupted' WHERE admission_id=?",
         (active.turn.admission_id,)),
        ("PAYLOAD_FINGERPRINT", "native",
         "UPDATE session_admissions SET payload_digest=? WHERE admission_id=?",
         ("0"*64, active.turn.admission_id)),
        ("CONSUMED_CAPTURE", "capture",
         "UPDATE native_capture SET phase='reserved' WHERE plan_id=? AND ordinal=?",
         (config.slot.plan_id, config.slot.ordinal)),
    )
    for name, which, sql, args in cases:
        with closing(sqlite3.connect(":memory:")) as n, closing(sqlite3.connect(":memory:")) as c:
            with _native_db(config) as native, _capture_db(config) as capture:
                native.backup(n)
                capture.backup(c)
            db = n if which == "native" else c
            need(db.execute(sql, args).rowcount == 1, "negative fixture update differed")
            db.commit()
            for conn in (n, c):
                conn.execute("PRAGMA query_only=ON")
                conn.execute("BEGIN")
            try:
                _verify_claim_snapshot(config, active, n, c)
            except EvidenceRefused:
                print("DURABLE_FENCE_REFUSED=" + name)
            else:
                raise RuntimeError("Durable fence accepted " + name)
    _revalidate_native_claim(config, active)
    print("DURABLE_CLAIM_FENCE_NEGATIVE_TESTS=7/7")


def protected_entry(tool_name, args, *, task_id, turn_id, session_id, tool_call_id):
    """Before central dispatch coercion, aliases, bridges and middleware."""
    config, claim = _config(), _active_claim()
    _revalidate_native_claim(config, claim)
    ids = DispatchIds(task_id, turn_id, session_id, tool_call_id)
    scope = DispatchScope(claim.turn, task_id, turn_id)
    check_entry(config.slot, scope, ids, tool_name=tool_name, args=args)
    with claim.lock:
        need(not claim.closed and claim.model_entered and claim.batch_entered,
             "protected sequential model batch not entered")
        if claim.scope is None:
            claim.scope, claim.ids = scope, ids
        else:
            need((claim.scope, claim.ids) == (scope, ids),
                 "different tool identity in one-shot qualification claim")


def protected_registry_dispatch(tool_name, original_args, effective_args, native_ids, invoke_registry):
    """Final native registry call; never an unrestricted bridge/connector."""
    config, claim = _config(), _active_claim()
    ids = DispatchIds(native_ids.task_id, native_ids.turn_id,
                      native_ids.session_id, native_ids.tool_call_id)
    with claim.lock:
        need(not claim.closed and claim.scope is not None and claim.ids == ids, "protected entry missing or changed")
        scope = claim.scope
    need(callable(invoke_registry), "fixed native registry callback required")

    def invoke(name, args):
        need(_active_claim() is claim, "protected native claim changed")
        need(_budget.get() is None, "nested qualification registry refused")
        budget = RegistryBudget(ids, args["command"])
        token = _budget.set(budget)
        try:
            result = invoke_registry(name, args)
            need(_active_claim() is claim, "protected native claim closed during registry execution")
            with budget.lock:
                need(budget.terminal_entered and budget.plan_seen and budget.foreground_entered,
                     "native terminal/foreground boundary was not reached")
            return result
        finally:
            with budget.lock:
                budget.closed = True
            _budget.reset(token)

    _revalidate_native_claim(config, claim)
    with _capture_db(config) as capture:
        return dispatch_once(capture, config.slot, scope, ids, tool_name=tool_name,
                             original_args=original_args, effective_args=effective_args,
                             invoke_registry=invoke)


def _active_budget(command, task_id, session_id):
    _active_claim()
    budget = _budget.get()
    need(isinstance(budget, RegistryBudget)
         and (command, task_id, session_id) == (budget.command, budget.ids.task_id, budget.ids.session_id),
         "protected registry terminal context differs")
    with budget.lock:
        need(not budget.closed, "protected registry terminal context closed")
    return budget


def protected_terminal_entry(command, *, task_id, session_id, background, timeout,
                             force, workdir, pty, notify_on_complete, watch_patterns,
                             host_local, completion_output_chars, heartbeat, persist_on_release):
    budget = _active_budget(command, task_id, session_id)
    need(background is False and timeout is None and force is False and workdir is None
         and pty is False and notify_on_complete is False and watch_patterns is None
         and host_local is False and type(completion_output_chars) is int and completion_output_chars == 0
         and type(heartbeat) is int and heartbeat == 0 and persist_on_release is False,
         "qualification terminal options differ")
    with budget.lock:
        need(not budget.closed and not budget.terminal_entered, "native terminal already entered")
        budget.terminal_entered = True


def protected_execution_plan(command, *, task_id, session_id, auto_background, promoted_from_foreground, background):
    budget = _active_budget(command, task_id, session_id)
    need(auto_background is None and promoted_from_foreground is None and background is False,
         "qualification background or foreground promotion refused")
    with budget.lock:
        need(not budget.closed and budget.terminal_entered and not budget.plan_seen, "native terminal plan phase differs")
        budget.plan_seen = True


def protected_foreground_entry(command, *, task_id, session_id, metered):
    budget = _active_budget(command, task_id, session_id)
    need(metered is True, "qualification internal host terminal refused")
    with budget.lock:
        need(not budget.closed and budget.terminal_entered and budget.plan_seen and not budget.foreground_entered,
             "native foreground attempt already used or unbound")
        budget.foreground_entered = True
    # Immediately before the real native foreground body, re-check the durable reservation.
    from lux_fixed_diagnostic_executor import _reserved_fence
    _reserved_fence(command, budget.ids)


def protected_ingress_entry(ref, record):
    """Validate the actual claimed context before any native ingress routing."""
    config, active = _config(), _active_claim()
    need(getattr(ref, "session_id", None) == active.turn.target,
         "native ingress ref differs")
    with _native_db(config) as native, _capture_db(config) as capture:
        observed = claimed_turn(capture, native, config.slot, record=record)
    need(observed == active.turn, "native ingress claim context differs")


def refuse_out_of_process_route():
    _active_claim()
    need(False, "qualification runtime permits only reviewed direct native ingress; managed/cron/proxy route refused")


def refuse_nonregistry_tool():
    _active_claim()
    need(False, "qualification runtime refuses inline, delegated, context-engine and memory execution")
