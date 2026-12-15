"""Maintenance transaction over a previously prepared exact production journal.

The transaction requires a host adapter with qualified drain, exclusive-writer,
peer isolation, native startup and health checks. It is not a permission grant.
No live entrypoint is exposed until those adapter gates are qualified.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Result:
    state: str
    reason: str = ''


def require(ok, reason):
    if ok is not True:
        raise RuntimeError(reason)


def install(tx, journal, host):
    """Stop only the selected service, apply, restart and verify disabled mode.

    The native drain stays in force during both starts, until the respective
    health/rollback gate passes. The host must persist maintenance ownership
    and recover interrupted operation from journal before another invocation.
    Unknown file drift or uncertain running work is never overwritten.
    """
    host.preflight(journal)   # exact manifest, authority, peer isolation, writer fence
    require(all(s=='old' for _,s in tx.inspect(journal)), 'original state required')
    host.record('begin')
    stopped=False
    try:
        host.begin_drain()
        require(host.drained(), 'native drain not confirmed')
        require(host.peers_unchanged(), 'peer boundary moved')
        host.record('stop_requested')
        host.stop_prime()
        require(host.exclusive_stopped(), 'exclusive stopped boundary not confirmed')
        stopped=True
        host.record('stopped')
        require(host.disabled(), 'wake policy unexpectedly enabled')
        require(all(s=='new' for _,s in tx.apply(journal)), 'candidate readback failed')
        host.record('candidate_installed')
        require(host.exclusive_stopped(), 'writer boundary changed')
        require(host.disabled(), 'wake policy unexpectedly enabled')
        require(host.imports_qualified('new'), 'candidate import health refused')
        host.record('candidate_start_requested')
        host.start_prime()
        stopped=False
        require(host.drained_health('new'), 'candidate drained startup unhealthy')
        require(host.peers_unchanged(), 'peer boundary moved')
        require(host.disabled(), 'wake policy unexpectedly enabled')
        require(all(s=='new' for _,s in tx.inspect(journal)), 'candidate changed on startup')
        host.record('candidate_drained_healthy')
        host.end_drain()
        require(host.serving_health('new'), 'candidate serving health not confirmed')
        require(host.peers_unchanged(), 'peer boundary moved')
        require(host.disabled(), 'wake policy unexpectedly enabled')
        host.record('installed_disabled')
        return Result('installed_disabled')
    except Exception as exc:
        # Never assume a timed-out stop/start succeeded. Re-observe the actual
        # service state; the host's exclusive_stopped gate is authoritative.
        host.record('failure')
        try:
            states=tx.inspect(journal)
            if all(s=='old' for _,s in states) and host.original_running():
                host.end_drain()
                require(host.serving_health('old'), 'original health unconfirmed')
                host.record('unchanged')
                return Result('unchanged', type(exc).__name__)
            # Candidate may have started, or start/stop may have timed out.
            # Do not stop a live service again until its own drain is verified.
            if host.exclusive_stopped() is not True:
                host.begin_drain()
                require(host.drained(), 'rollback drain not confirmed')
                require(host.peers_unchanged(), 'peer boundary moved')
                host.stop_prime()
            require(host.exclusive_stopped(), 'rollback writer boundary unconfirmed')
            require(host.peers_unchanged(), 'peer boundary moved')
            require(host.disabled(), 'wake policy unexpectedly enabled')
            host.record('rollback_started')
            require(all(s=='old' for _,s in tx.rollback(journal)), 'original readback failed')
            require(host.imports_qualified('old'), 'original import health refused')
            host.record('original_start_requested')
            host.start_prime()
            require(host.drained_health('old'), 'original drained startup unhealthy')
            require(host.peers_unchanged(), 'peer boundary moved')
            host.end_drain()
            require(host.serving_health('old'), 'original serving health not confirmed')
            require(host.peers_unchanged(), 'peer boundary moved')
            host.record('rolled_back')
            return Result('rolled_back',type(exc).__name__)
        except Exception as recovery:
            # Leave owned drain/journal in place. No blind restart or destructive
            # reset. Operator must inspect actual service + native pending work.
            host.record('recovery_required')
            return Result('recovery_required',type(recovery).__name__)
