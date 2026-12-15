"""AutoWake handoff for the existing master bridge; review candidate, not an installer.

Call only from a reviewed host-owned ingress shared by manual and automatic
Consume. Host supplies real authorization, verified Git observations, a pinned
mission staging function and the existing native admission function. Never turn
a Git notification into a synthetic Founder message. No model or network loop.
"""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import re
import subprocess

from master_alignment_guard import capture, _git, _head
from mission_publication_gate import approved_origin

from autobridge_wake import ConsumeWake, DirectiveRevision, WakeClaims, validate_consume_wake


@dataclass(frozen=True)
class PinnedMission:
    digest: str
    base: str
    blob: str
    cycle: str


@dataclass(frozen=True)
class VerifiedRemoteReceipt:
    mission: PinnedMission
    observed_main: str
    reported_disposition: str
    current_instruction: bool


def _active_at(repo, commit, blob, extract_active):
    """Read actual Git bytes, with the installed host's active-task parser."""
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or not re.fullmatch(r"[a-f0-9]{40}", blob):
        raise ValueError("invalid pinned Git identity")
    actual = _git(repo, "rev-parse", commit + ":TO_PRIME.md").decode("ascii").strip()
    if actual != blob:
        raise ValueError("directive blob does not match commit")
    raw = _git(repo, "cat-file", "blob", blob)
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if digest != blob:
        raise ValueError("directive bytes do not match object")
    active = extract_active(raw)
    if not isinstance(active, str) or not active.strip() or len(active) > 16000:
        raise ValueError("invalid active directive")
    return hashlib.sha256(active.encode("utf-8")).hexdigest()


def observe_master_wake(repo, wake, *, authenticated, approved_blob, extract_active):
    """Trusted host only: turn a wake hint into independently observed Git facts.

    approved_blob must come from an existing, currently valid host authorization
    for the exact bounded operation, never from the wake, model or publication
    mode. The installed host supplies its actual active-task parser. No scope or
    authority is granted here. Manual ingress uses wake=None after authentication;
    automatic ingress supplies the authenticated envelope. No write to GitHub.
    """
    if authenticated is not True:
        raise PermissionError("unauthenticated master ingress")
    if not isinstance(approved_blob, str) or not re.fullmatch(r"[a-f0-9]{40}", approved_blob):
        raise PermissionError("exact reviewed directive authorization required")
    if wake is not None and (
            not isinstance(wake, ConsumeWake)
            or (wake.repository, wake.lane) != ("Javalin13/ryzen-core", "master")
            or not re.fullmatch(r"[a-f0-9]{40}", wake.commit)
            or not re.fullmatch(r"[a-f0-9]{40}", wake.blob)):
        raise ValueError("invalid wake envelope")
    if not approved_origin(repo):
        raise PermissionError("unexpected master origin")
    snap = capture(repo)
    blob = dict(snap.blobs)["TO_PRIME.md"]
    if blob != approved_blob:
        raise PermissionError("current directive not within reviewed authorization")
    digest = _active_at(repo, snap.head, blob, extract_active)
    current = DirectiveRevision(snap.head, blob, digest)
    if wake is None:
        wake = ConsumeWake("Javalin13/ryzen-core", "master", snap.head, blob)
    _git(repo, "merge-base", "--is-ancestor", wake.commit, current.commit)
    observed = _active_at(repo, wake.commit, wake.blob, extract_active)
    if observed != digest:
        raise ValueError("wake directive has been superseded")
    if _head(repo) != snap.head:
        raise RuntimeError("remote moved during wake observation")
    return wake, current, observed


class NativeWakeClaims(WakeClaims):
    """One active mission across different digests in this master lane.

    Use a dedicated protected SQLite database; both native entry paths must
    share it. No retry after dispatch begins without verified reconciliation.
    """
    def __init__(self, path):
        super().__init__(path)
        with closing(self._connect()) as db, db:
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS wake_one_active
                ON wake_claims((1)) WHERE state != 'receipted'""")
            db.execute("""CREATE TABLE IF NOT EXISTS wake_missions (
                digest TEXT PRIMARY KEY, cycle TEXT NOT NULL UNIQUE)""")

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
            row = db.execute("""SELECT digest, admitted_commit, admitted_blob,
                state FROM wake_claims WHERE state != 'receipted'""").fetchone()
            if row:
                if row[0] != digest or row[3] != 'claimed':
                    return None  # busy or uncertain; reconcile, never replay
                binding = db.execute("SELECT cycle FROM wake_missions WHERE digest=?",
                                     (digest,)).fetchone()
                if binding is None:
                    raise RuntimeError("legacy active claim; reconcile first")
                return PinnedMission(digest, row[1], row[2], binding[0])
            if db.execute("SELECT 1 FROM wake_claims WHERE digest=?", (digest,)).fetchone():
                return None
            import uuid
            cycle = "mission-" + uuid.uuid4().hex
            db.execute("INSERT INTO wake_claims VALUES (?, ?, ?, 'claimed', NULL)",
                       (digest, current.commit, current.blob))
            db.execute("INSERT INTO wake_missions VALUES (?, ?)", (digest, cycle))
            return PinnedMission(digest, current.commit, current.blob, cycle)

    def reserve_canonical(self, repo, wake, previous_active_digest, *,
                          authenticated, approved_blob, extract_active):
        """Shared manual/automatic source observation and durable reservation.

        Both entrypoints must use this same database and the same installed
        parser. The trusted host must independently establish authorization
        and current actionability, including for manual Consume. This method
        never establishes standing permission or runs a native turn.
        """
        wake, current, observed = observe_master_wake(
            repo, wake, authenticated=authenticated, approved_blob=approved_blob,
            extract_active=extract_active)
        return self.reserve(
            wake, current, previous_active_digest, authenticated=True,
            actionable=True, is_ancestor=True, observed_wake_blob=wake.blob,
            observed_wake_active_digest=observed)

    def _pinned_transition(self, mission, before, after):
        with closing(self._connect()) as db, db:
            return db.execute("""UPDATE wake_claims SET state=?
                WHERE digest=? AND admitted_commit=? AND admitted_blob=?
                AND state=? AND EXISTS (SELECT 1 FROM wake_missions
                WHERE digest=? AND cycle=?)""",
                (after, mission.digest, mission.base, mission.blob, before,
                 mission.digest, mission.cycle)).rowcount == 1

    def begin_staging(self, mission):
        return self._pinned_transition(mission, "claimed", "staging")

    def release_denied_stage(self, mission):
        return self._pinned_transition(mission, "staging", "claimed")

    def begin_pinned(self, mission):
        return self._pinned_transition(mission, "staging", "dispatch_started")

    def begin_dispatch(self, *args, **kwargs):
        raise RuntimeError("use pinned native admission")

    def admit(self, *args, **kwargs):
        raise RuntimeError("use shared native reserve/dispatch path")

    def finish(self, mission, *, receipt_commit, verified_receipt):
        """Only a trusted verifier's exact binding can close the active claim."""
        if (not re.fullmatch(r"[0-9a-f]{40}", receipt_commit)
                or verified_receipt != (mission.cycle, mission.base, mission.blob)):
            raise ValueError("receipt not correlated")
        with closing(self._connect()) as db, db:
            row = db.execute("""SELECT c.admitted_commit, c.admitted_blob, m.cycle
                FROM wake_claims c JOIN wake_missions m USING(digest)
                WHERE c.digest=?""", (mission.digest,)).fetchone()
            if row != (mission.base, mission.blob, mission.cycle):
                raise ValueError("not the admitted mission")
            return db.execute("""UPDATE wake_claims SET state='receipted', receipt=?
                WHERE digest=? AND state='dispatched'""",
                (receipt_commit, mission.digest)).rowcount == 1

    def active_mission(self):
        """Read the exact durable outstanding claim; never retry or mutate it."""
        with closing(self._connect()) as db, db:
            row = db.execute("""SELECT c.digest, c.admitted_commit, c.admitted_blob,
                m.cycle, c.state FROM wake_claims c LEFT JOIN wake_missions m USING(digest)
                WHERE c.state != 'receipted'""").fetchone()
        if row is None:
            return None
        if row[3] is None:
            raise RuntimeError("legacy active claim; reconcile first")
        return PinnedMission(*row[:4]), row[4]

    def reconcile_remote_receipt(self, mission, repo):
        """Close a dispatched claim only on the existing installed verifier.

        repo is the trusted host's master checkout, not a notification field.
        Return the verified canonical observation or None; no model text,
        receipt publication, redispatch, or objective-success inference.
        If Git moves during verification, leave the claim active.
        """
        with closing(self._connect()) as db:
            row = db.execute("""SELECT c.admitted_commit, c.admitted_blob, m.cycle,
                c.state, c.receipt FROM wake_claims c JOIN wake_missions m USING(digest)
                WHERE c.digest=?""", (mission.digest,)).fetchone()
        if row != (mission.base, mission.blob, mission.cycle, "dispatched", None):
            return None
        if not approved_origin(repo):
            raise PermissionError("unexpected master origin")
        before = capture(repo)
        _git(repo, "merge-base", "--is-ancestor", mission.base, before.head)
        actual_blob = _git(repo, "rev-parse", mission.base + ":TO_PRIME.md").decode().strip()
        if actual_blob != mission.blob:
            raise ValueError("pinned directive mismatch")
        result = subprocess.run(
            ["/usr/bin/python3", "-I", "/opt/ryz3n-prime-control/dispatch_freshness.py",
             "--verify", mission.cycle, mission.base],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=220, check=False)
        if result.returncode:
            return None
        match = re.fullmatch(
            r"(AMBER|BLOCKED): reported (GREEN|AMBER|RED|BLOCKED); receipt verified on remote main ([a-f0-9]{12})\. (Current instruction\.|Historical receipt; instruction superseded\.) LUX review required\. Sync",
            result.stdout.strip())
        if not match or match[3] != before.head[:12]:
            return None
        if match[1] != ("BLOCKED" if match[2] == "BLOCKED" else "AMBER"):
            return None
        after = capture(repo)
        if after != before or _head(repo) != before.head:
            return None
        if not self.finish(mission, receipt_commit=before.head,
                           verified_receipt=(mission.cycle, mission.base, mission.blob)):
            return None
        return VerifiedRemoteReceipt(mission, before.head, match[2],
                                     match[4] == "Current instruction.")

    def mark_receipted(self, *args, **kwargs):
        raise RuntimeError("use correlated finish")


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
    # Take the durable staging slot before any staging side effect.
    # An exception or cancellation leaves staging uncertain; never replay it.
    if not claims.begin_staging(mission):
        return "already_started"
    if await stage_and_authorize(mission) is not True:
        if not claims.release_denied_stage(mission):
            raise RuntimeError("stage disposition uncertain; reconcile")
        return "not_authorized_or_stale"
    if not claims.begin_pinned(mission):
        return "already_started"
    if await native_admit(mission) is not True:
        return "admission_unconfirmed"
    if not claims.mark_dispatched(mission.digest):
        raise RuntimeError("admission recorded by host; reconcile durable claim")
    return "admitted_not_completed"
