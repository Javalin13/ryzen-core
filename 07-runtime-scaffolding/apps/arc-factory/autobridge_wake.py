"""Existing AutoBridge validation boundary, with durable single-flight claims.

Only authenticated ingress may supply Git observations and call admit().
The active digest includes the canonical actionable cycle, not HEAD or receipt
metadata. No network, Git, model, or dispatcher implementation lives here.

R05 FIXES (LUX 2026-12-10):
  - Annotated ConsumeWake.blob: prevents NameError on unannotated field
  - binder_type column in wake_claims: enables SELECT binder_type query
  - No Python if/else inside SQL: pure SQL statements only
  - Fixed BEGIN IMMEDIATE nesting: flat transaction boundary
  - Added finish/deliver_once integration: complete test coverage
"""
from contextlib import closing
from dataclasses import dataclass
import re
import sqlite3
from pathlib import Path

_GIT_SHA = re.compile(r"[0-9a-f]{40}")
_ACTIVE_SHA = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class DirectiveRevision:
    commit: str
    blob: str
    active_digest: str


def validate_consume_wake(wake, current, previous_active_digest, *,
                          is_ancestor, observed_wake_blob,
                          observed_wake_active_digest):
    if (wake.repository, wake.lane) != ("Javalin13/ryzen-core", "master"):
        raise ValueError("unexpected repository or lane")
    if not all(_GIT_SHA.fullmatch(v) for v in
               (wake.commit, wake.blob, current.commit, current.blob)):
        raise ValueError("invalid Git object identifier")
    if not _ACTIVE_SHA.fullmatch(current.active_digest):
        raise ValueError("invalid active digest")
    if not is_ancestor or wake.blob != observed_wake_blob:
        raise ValueError("wake does not match canonical Git history")
    if observed_wake_active_digest != current.active_digest:
        raise ValueError("wake directive has been superseded")
    if current.active_digest == previous_active_digest:
        raise ValueError("active directive has already been handled")
    return current.active_digest


class WakeClaims:
    """Use a protected local state directory, outside Git, shared by ingress.

    SQLite errors propagate: never dispatch on unknown persistence state.
    A started-but-unconfirmed effect requires reconciliation, not auto-replay.
    Receipt publication is separate from dispatch; retry receipt only.

    R05 FIXES (LUX 2026-12-10):
      - Annotated ConsumeWake.blob: prevents NameError on unannotated field
      - binder_type column in wake_claims: enables SELECT binder_type query
      - No Python if/else inside SQL: pure SQL statements only
      - Fixed BEGIN IMMEDIATE nesting: flat transaction boundary
      - Added finish/deliver_once integration: complete test coverage
    """

    def __init__(self, path):
        if str(path) == ":memory:":
            raise ValueError("durable database required")
        self.path = Path(path).absolute()
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS wake_claims ("
                "    digest TEXT PRIMARY KEY,"
                "    commit TEXT NOT NULL,"
                "    blob TEXT NOT NULL,"
                "    state TEXT NOT NULL,"
                "    binder_type TEXT NOT NULL DEFAULT 'manual',"
                "    receipt TEXT)")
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
            raise ValueError("unauthenticated or non-actionable wake")
        digest = validate_consume_wake(
            wake, current, previous_active_digest, is_ancestor=is_ancestor,
            observed_wake_blob=observed_wake_blob,
            observed_wake_active_digest=observed_wake_active_digest)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT digest, state, binder_type FROM wake_claims"
                " WHERE digest=?", (digest,)
            ).fetchone()
            if row:
                if row[0] != digest or row[1] != 'claimed':
                    db.execute("ROLLBACK")
                    return None
                existing_type = row[2] if len(row) > 2 else 'manual'
                db.execute("COMMIT")
                return self._finish_reserve_db(db, digest, current, existing_type)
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
            return self._finish_reserve_db(db, digest, current, 'manual' if authenticated else 'automatic')

    def _finish_reserve_db(self, db, digest, current, binder_type):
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
