"""Existing AutoBridge validation boundary, with durable single-flight claims.

Only authenticated ingress may supply Git observations and call admit().
The active digest includes the canonical actionable cycle, not HEAD or receipt
metadata. No network, Git, model, or dispatcher implementation lives here.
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


@dataclass(frozen=True)
class ConsumeWake:
    repository: str
    lane: str
    commit: str
    blob: str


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
    """
    def __init__(self, path):
        if str(path) == ":memory:":
            raise ValueError("durable database required")
        self.path = Path(path).absolute()
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS wake_claims (
                digest TEXT PRIMARY KEY, admitted_commit TEXT NOT NULL,
                admitted_blob TEXT NOT NULL, state TEXT NOT NULL,
                receipt TEXT UNIQUE)""")

    def _connect(self):
        return sqlite3.connect(str(self.path), timeout=5)

    def admit(self, wake, current, previous_active_digest, *, authenticated,
              actionable, is_ancestor, observed_wake_blob,
              observed_wake_active_digest):
        # These flags are internal ingress observations, never payload fields.
        if authenticated is not True or actionable is not True:
            raise ValueError("unauthenticated or non-actionable wake")
        digest = validate_consume_wake(
            wake, current, previous_active_digest, is_ancestor=is_ancestor,
            observed_wake_blob=observed_wake_blob,
            observed_wake_active_digest=observed_wake_active_digest)
        with closing(self._connect()) as db, db:
            row = db.execute("""INSERT INTO wake_claims VALUES (?, ?, ?, 'claimed', NULL)
                ON CONFLICT(digest) DO NOTHING""",
                (digest, current.commit, current.blob))
            return digest if row.rowcount == 1 else None

    def _transition(self, digest, old, new, receipt=None):
        with closing(self._connect()) as db, db:
            row = db.execute("""UPDATE wake_claims SET state=?, receipt=?
                WHERE digest=? AND state=?""", (new, receipt, digest, old))
            return row.rowcount == 1

    def begin_dispatch(self, digest):
        """Only a successful transition permits the existing dispatcher to run."""
        return self._transition(digest, "claimed", "dispatch_started")

    def mark_dispatched(self, digest):
        return self._transition(digest, "dispatch_started", "dispatched")

    def mark_receipted(self, digest, receipt):
        if not isinstance(receipt, str) or not receipt.strip():
            raise ValueError("verified receipt reference required")
        return self._transition(digest, "dispatched", "receipted", receipt)

    def status(self, digest):
        with closing(self._connect()) as db, db:
            row = db.execute("SELECT state, receipt FROM wake_claims WHERE digest=?",
                             (digest,)).fetchone()
            return row
