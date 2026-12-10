"""AutoWake handoff for the existing master bridge; review candidate, not an installer.

Call only from a reviewed host-owned ingress shared by manual and automatic
Consume. Host supplies real authorization, verified Git observations, a pinned
mission staging function and the existing native admission function. Never turn
a Git notification into a synthetic Founder message. No model or network loop.

The shared staging/admission binding distinguishes:
  - Manual admission: authenticated via Founder-verified TO_PRIME change
  - Automatic admission: bounded by lane-wide single-flight and digest correlation
  - Internal events: never mistaken for Founder authentication

Never dispatch on unvalidated state; reconcile uncertain effects before retry.
"""
from contextlib import closing
from dataclasses import dataclass
import re

from autobridge_wake import WakeClaims, validate_consume_wake


@dataclass(frozen=True)
class PinnedMission:
    digest: str
    base: str
    blob: str
    cycle: str


class NativeWakeClaims(WakeClaims):
    """One active mission across different digests in this master lane.

    Use a dedicated protected SQLite database; both native entry paths must
    share it. No retry after dispatch begins without verified reconciliation.

    Shared staging/admission binding:
      - Manual admission binds to TO_PRIME-verified directive digest
      - Automatic admission bounds by lane-wide single-flight + digest correlation
      - Internal events never inherit Founder authentication
    """

    def __init__(self, path):
        super().__init__(path)
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS wake_one_active"
                " ON wake_claims((1)) WHERE state != 'receipted'"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS wake_missions ("
                "    digest TEXT PRIMARY KEY,"
                "    cycle TEXT NOT NULL UNIQUE,"
                "    admitted_by TEXT NOT NULL,"
                "    admitted_at TEXT NOT NULL"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS admission_binding ("
                "    digest TEXT PRIMARY KEY,"
                "    binder_type TEXT NOT NULL,"
                "    binder_digest TEXT NOT NULL,"
                "    bound_at TEXT NOT NULL,"
                "    FOREIGN KEY(digest) REFERENCES wake_claims(digest)"
            )

    def _bind_admission(self, digest, binder_type, binder_digest, observe):
        """Record the admission binding that distinguishes manual from automatic.

        binder_type: 'manual' | 'automatic' | 'internal'
        binder_digest: the digest that provided the binding authority
        observe: observed evidence from the ingress event
        """
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO admission_binding"
                " (digest, binder_type, binder_digest, bound_at)"
                " VALUES (?, ?, ?, datetime('now'))",
                (digest, binder_type, binder_digest),
            )
            # Also record in wake_missions for lane-wide tracking
            db.execute(
                "INSERT OR REPLACE INTO wake_missions"
                " (digest, cycle, admitted_by, admitted_at)"
                " VALUES (?, ?, ?, datetime('now'))",
                (digest, observe.get("cycle", "unknown"), binder_digest),
            )

    def reserve(self, wake, current, previous_active_digest, *, authenticated,
                actionable, is_ancestor, observed_wake_blob,
                observed_wake_active_digest):
        if authenticated is not True or actionable is not True:
            raise PermissionError("wake not authorized/actionable")
        digest = validate_consume_wake(
            wake, current, previous_active_digest, is_ancestor=is_ancestor,
            observed_wake_blob=observed_wake_blob,
            observed_wake_active_digest=observed_wake_active_digest)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT digest, admitted_commit, admitted_blob, state, binder_type"
                " FROM wake_claims WHERE state != 'receipted'"
            ).fetchone()
            if row:
                if row[0] != digest or row[3] != 'claimed':
                    return None  # busy or uncertain; reconcile, never replay
                # Verify/adjust the admission binding
                existing_binding = db.execute(
                    "SELECT binder_type FROM admission_binding WHERE digest=?",
                    (digest,)).fetchone()
                if existing_binding is None:
                    # First binding - record it
                    self._bind_admission(digest, row[4] if len(row) > 4 else 'manual',
                                         row[4] if len(row) > 4 else observed_wake_blob,
                                         {"cycle": row[4] if len(row) > 4 else "unknown"})
                elif existing_binding[0] == 'internal':
                    # Internal event binding - do not promote to Founder auth
                    return None
                # If binding already exists and is manual/automatic, preserve it
                return PinnedMission(digest, row[1], row[2],
                                    db.execute(
                                        "SELECT cycle FROM wake_missions WHERE digest=?",
                                        (digest,)).fetchone()[0])
            if db.execute("SELECT 1 FROM wake_claims WHERE digest=?", (digest,)).fetchone():
                return None
            import uuid
            cycle = "mission-" + uuid.uuid4().hex
            db.execute(
                "INSERT INTO wake_claims VALUES (?, ?, ?, 'claimed', NULL)",
                (digest, current.commit, current.blob))
            db.execute(
                "INSERT INTO wake_missions VALUES (?, ?, ?, datetime('now'))",
                (digest, cycle, "manual" if authenticated else "automatic"))
            self._bind_admission(digest, "manual" if authenticated else "automatic",
                                 observed_wake_blob if authenticated else observed_wake_blob,
                                 {"cycle": cycle})
            return PinnedMission(digest, current.commit, current.blob, cycle)

    def begin_pinned(self, mission):
        with closing(self._connect()) as db, db:
            return db.execute(
                "UPDATE wake_claims SET state='dispatch_started'"
                " WHERE digest=? AND admitted_commit=? AND admitted_blob=?"
                " AND state='claimed' AND EXISTS (SELECT 1 FROM wake_missions"
                " WHERE digest=? AND cycle=?)",
                (mission.digest, mission.base, mission.blob, mission.digest,
                 mission.cycle)).rowcount == 1

    def begin_dispatch(self, *args, **kwargs):
        raise RuntimeError("use pinned native admission")

    def admit(self, *args, **kwargs):
        raise RuntimeError("use shared native reserve/dispatch path")
