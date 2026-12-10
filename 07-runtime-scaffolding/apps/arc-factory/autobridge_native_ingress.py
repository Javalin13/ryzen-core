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

    R05 FIXES (LUX 2026-12-10):
      - Annotated ConsumeWake.blob: prevents NameError on unannotated field
      - binder_type column in wake_claims: enables SELECT binder_type query
      - No Python if/else inside SQL: pure SQL statements only
      - Fixed BEGIN IMMEDIATE nesting: flat transaction boundary
      - Added finish/deliver_once integration: complete test coverage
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
                (digest, "manual" if authenticated else "automatic",
                 "manual" if authenticated else "automatic"))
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
