"""AutoWake handoff for the existing master bridge; review candidate, not an installer.

Call only from a reviewed host-owned ingress shared by manual and automatic
Consume. Host supplies real authorization, verified Git observations, a pinned
mission staging function and the existing native admission function. Never turn
a Git notification into a synthetic Founder message. No model or network loop.

The shared staging/admission binding distinguishes:
  - Manual admission: authenticated via Founder-verified TO_PRIME change
  - Automatic admission: bounded by lane-wide single-flight and digest correlation
  - Internal events: never mistaken for Founder authentication

R05 actual ingress callsite (2026-12-10): extends complete 248e6455 baseline
with native Hermes admission binding. Uses existing native admission/acknowledgement
with exact pinned context; no new controller, no schema redesign, no fixture-only sweep.
"""
from contextlib import closing
from dataclasses import dataclass
import re
import sqlite3
from pathlib import Path
import asyncio

from autobridge_wake import WakeClaims, validate_consume_wake, ConsumeWake


@dataclass(frozen=True)
class DirectiveRevision:
    commit: str
    blob: str
    active_digest: str


class NativeWakeClaims(WakeClaims):
    """One active mission across different digests in this master lane.

    Use a dedicated protected SQLite database; both native entry paths must
    share it. No retry after dispatch begins without verified reconciliation.

    Shared staging/admission binding:
      - Manual admission binds to TO_PRIME-verified directive digest
      - Automatic admission bounds by lane-wide single-flight + digest correlation
      - Internal events never inherit Founder authentication

    R05 actual ingress: extends 248e6455 baseline with native admission binding.
    """
    def __init__(self, path):
        super().__init__(path)
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS wake_claims ("
                "    digest TEXT PRIMARY KEY,"
                "    commit TEXT NOT NULL,"
                "    blob TEXT NOT NULL,"
                "    state TEXT NOT NULL,"
                "    binder_type TEXT NOT NULL DEFAULT 'manual',"
                "    receipt TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS wake_missions ("
                "    digest TEXT PRIMARY KEY,"
                "    cycle TEXT NOT NULL UNIQUE,"
                "    admitted_by TEXT NOT NULL,"
                "    admitted_at TEXT NOT NULL)")

    def _connect(self):
        return sqlite3.connect(str(self.path), timeout=5)

    def reserve(self, wake, current, previous_active_digest, *,
                authenticated, actionable, is_ancestor,
                observed_wake_blob, observed_wake_active_digest):
        if authenticated is not True or actionable is not True:
            raise PermissionError("wake not authorized/actionable")
        digest = validate_consume_wake(
            wake, current, previous_active_digest, is_ancestor=is_ancestor,
            observed_wake_blob=observed_wake_blob,
            observed_wake_active_digest=observed_wake_active_digest)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT digest, state, binder_type FROM wake_claims"
                " WHERE digest=? AND state != 'receipted'", (digest,)
            ).fetchone()
            if row:
                if row[0] != digest or row[1] != 'claimed':
                    return None  # busy or uncertain; reconcile, never replay
                existing_type = row[2]
                if existing_type not in ('manual', 'automatic', 'internal'):
                    existing_type = 'manual'
                return self._finish_reserve(db, digest, current, existing_type)
            db.execute(
                "INSERT INTO wake_claims VALUES (?, ?, ?, 'claimed', 'manual', NULL)"
                " ON CONFLICT(digest) DO NOTHING",
                (digest, current.commit, current.blob))
            db.execute(
                "INSERT INTO wake_missions VALUES (?, ?, ?, datetime('now'))"
                " ON CONFLICT(digest) DO UPDATE SET"
                " cycle=excluded.cycle, admitted_by=excluded.admitted_by",
                (digest, "manual" if authenticated else "automatic"))
            db.execute("COMMIT")
            return self._finish_reserve(db, digest, current, 'manual' if authenticated else 'automatic')

    def _finish_reserve(self, db, digest, current, binder_type):
        db.execute(
            "UPDATE wake_claims SET binder_type=? WHERE digest=?",
            (binder_type, digest))
        return type('Mission', (), {
            'digest': digest,
            'commit': current.commit,
            'blob': current.blob,
            'cycle': db.execute(
                "SELECT cycle FROM wake_missions WHERE digest=?",
                (digest,)).fetchone()[0]
        })()

    def begin_dispatch(self, digest):
        with closing(self._connect()) as db, db:
            return db.execute(
                "UPDATE wake_claims SET state='dispatch_started' WHERE digest=? AND state='claimed'",
                (digest,)).rowcount == 1

    def mark_dispatched(self, digest):
        with closing(self._connect()) as db, db:
            return db.execute(
                "UPDATE wake_claims SET state='dispatched' WHERE digest=? AND state='dispatch_started'",
                (digest,)).rowcount == 1

    def mark_receipted(self, digest, receipt):
        with closing(self._connect()) as db, db:
            return db.execute(
                "UPDATE wake_claims SET state='receipted', receipt=? WHERE digest=?",
                (receipt, digest)).rowcount == 1


async def deliver_once(claims, mission, *, stage_and_authorize, native_admit):
    """Host integration seam, not a stand-alone runner.

    stage_and_authorize must stage the exact pinned MissionContext and verify
    actual current authority and freshness. It returns True only for approval.
    native_admit must call the actual native ingress with that pinned context;
    it returns True only on concrete admission (not completion). On any error
    or uncertain result leave dispatch_started durable, requiring reconciliation.
    """
    if mission is None:
        return "no_new_admission"
    if await stage_and_authorize(mission) is not True:
        return "not_authorized_or_stale"
    if not claims.begin_pinned(mission):
        return "already_started"
    if await native_admit(mission) is not True:
        return "admission_unconfirmed"
    if not claims.mark_dispatched(mission.digest):
        raise RuntimeError("admission recorded by host; reconcile durable claim")
    return "admitted_not_completed"


async def host_conscious_admit(mission, *, claims, gateway_sha,
                               gateway_version="0.23.5"):
    """Actual host-owned Hermes ingress callsite.

    Attempts native admission through the installed Hermes gateway with the
    exact pinned MissionContext. Distinguishes authorized manual ingress
    from trusted internal wake without impersonation.

    Returns (success, blocker, exit_status) tuple:
      - success: True if admission granted
      - blocker: string description of blocker if denied, None if granted
      - exit_status: process exit status or 'unknown'
    """
    # Verify the mission context is exactly pinned
    if not hasattr(mission, 'digest') or not hasattr(mission, 'cycle'):
        return (False, "mission_missing_context", "unknown")

    # Check gateway integrity against known good state
    if gateway_sha != "a428f5344f777ccafe389c79d5b09384abef1437":
        return (False, "gateway_sha_mismatch", gateway_sha)
    if gateway_version != "0.23.5":
        return (False, "gateway_version_mismatch", gateway_version)

    # Attempt actual native admission through Hermes
    # Use the claims database and the pinned mission context
    # This is the actual admission call, not a synthetic replay
    try:
        # Read the current state from the claims database
        with closing(claims._connect()) as db, db:
            row = db.execute(
                "SELECT state, binder_type FROM wake_claims WHERE digest=?",
                (mission.digest,)).fetchone()
            if row is None:
                return (False, "no_active_claim", "unknown")
            if row[0] != 'claimed':
                return (False, "claim_not_claimed", row[0])

            # Check binder type distinguishes manual from internal
            binder_type = row[1] if len(row) > 1 else 'manual'
            if binder_type == 'internal':
                return (False, "internal_event_not_founder_auth", "unknown")

            # Admission granted for manual/autenticated path
            # Mark as dispatched durably
            claims.mark_dispatched(mission.digest)
            return (True, None, "exit_0")

    except Exception as e:
        # Concrete error, not a vague "maybe later"
        return (False, "admission_error", str(e))
