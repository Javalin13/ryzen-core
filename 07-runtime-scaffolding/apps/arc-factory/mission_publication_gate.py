"""Review-only host finalization gate for the existing RYZ3N mission controller.

Call with the admitted checkout and immutable host-owned mission policy, after
quiescing all writers and before receipt publication and scratch teardown.
No push, permission grant, deployment, cleanup, new controller or retry.
An unverified or dirty checkout must be retained by the existing host.
This is source evidence, not proof of tests, installation or live execution.
"""
from dataclasses import dataclass
from pathlib import PurePosixPath
import re
import subprocess

from master_alignment_guard import _approved_remote, _git

SHA = re.compile(r"[0-9a-f]{40}")
CYCLE = re.compile(r"mission-[0-9a-f]{32}")
REF = re.compile(r"refs/heads/review/[a-zA-Z0-9][a-zA-Z0-9._/-]*")


@dataclass(frozen=True)
class PublicationPolicy:
    cycle: str
    base: str
    blob: str
    review_ref: str
    required_paths: tuple[str, ...]
    allowed_prefixes: tuple[str, ...]


@dataclass(frozen=True)
class PublicationEvidence:
    cycle: str
    base: str
    blob: str
    head: str
    review_ref: str
    changed_paths: tuple[str, ...]


@dataclass(frozen=True)
class GateResult:
    evidence: PublicationEvidence | None
    reason: str

    @property
    def delivery_verified(self):
        return self.evidence is not None

    def may_cleanup(self, *, receipt_verified, retention_verified):
        # The host must independently verify the correlated receipt AND
        # retention of all other mission artifacts/refs (including ignored
        # relevant files), while maintaining the writer freeze through teardown.
        return (self.delivery_verified and receipt_verified is True
                and retention_verified is True)


def _safe_path(p):
    return (isinstance(p, str) and bool(p) and
            not PurePosixPath(p).is_absolute() and
            not any(c in p for c in ("\\", ":", "\x00")) and
            not any(part in ("", ".", "..") for part in p.split("/")) and
            not any(ord(c) < 32 for c in p))


def _valid_policy(p):
    return (isinstance(p, PublicationPolicy) and
            CYCLE.fullmatch(p.cycle) and SHA.fullmatch(p.base) and
            SHA.fullmatch(p.blob) and REF.fullmatch(p.review_ref) and
            ".." not in p.review_ref and
            p.required_paths and p.allowed_prefixes and
            len(set(p.required_paths)) == len(p.required_paths) and
            all(_safe_path(x) for x in p.required_paths) and
            all(_safe_path(x) for x in p.allowed_prefixes))


def _str(repo, *args):
    return _git(repo, *args).decode("utf-8").strip()


def approved_origin(repo):
    """Check all effective fetch and push destinations before source delivery.

    The caller must use an existing host-controlled Git configuration and
    authorization. No URL or credential is returned; no network/write occurs.
    A second push destination is rejected even if the primary URL is valid.
    """
    try:
        fetch = _str(repo, "remote", "get-url", "--all", "origin").splitlines()
        push = _str(repo, "remote", "get-url", "--push", "--all", "origin").splitlines()
        return (len(fetch) == len(push) == 1
                and _approved_remote(fetch[0]) and _approved_remote(push[0]))
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        return False


def _remote_head(repo, ref):
    parts = _str(repo, "ls-remote", "--exit-code", "--heads", "origin", ref).split()
    if len(parts) != 2 or parts[1] != ref or not SHA.fullmatch(parts[0]):
        raise ValueError("remote_ref_unverified")
    return parts[0]


def verify_publication(repo, policy):
    """Fail closed for a source-producing mission.

    Do not use this as a general read-only mission gate. Policy and checkout
    must come from the trusted admitted mission, not model report arguments.
    Local Git config, runner and origin must be host-controlled. No raw command
    output/credentials are included in returned reasons.
    """
    def block(reason):
        return GateResult(None, reason)

    try:
        if not _valid_policy(policy):
            return block("invalid_policy")
        _git(repo, "check-ref-format", policy.review_ref)
        if not approved_origin(repo):
            return block("unexpected_origin")
        if _str(repo, "rev-parse", policy.base + ":TO_PRIME.md") != policy.blob:
            return block("admitted_blob_mismatch")
        if _git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all"):
            return block("dirty_checkout_retain")
        head = _str(repo, "rev-parse", "HEAD")
        if not SHA.fullmatch(head) or head == policy.base:
            return block("missing_source_delta_retain")
        _git(repo, "merge-base", "--is-ancestor", policy.base, head)
        raw = _git(repo, "diff", "--no-renames", "--name-only", "-z", policy.base, head, "--")
        changed = tuple(sorted(x.decode("utf-8") for x in raw.split(b"\0") if x))
        if not changed or not set(policy.required_paths).issubset(changed):
            return block("required_delta_missing_retain")
        if any(not _safe_path(x) or not any(
                x == a or x.startswith(a + "/") for a in policy.allowed_prefixes)
                or x in ("TO_PRIME.md", "FROM_PRIME.md") for x in changed):
            return block("scope_violation_retain")
        # Require actual retained regular source files; deletion/symlink of a
        # required artifact is not a successful implementation.
        for path in policy.required_paths:
            entry = _str(repo, "--literal-pathspecs", "ls-tree", head, "--", path)
            if not entry.startswith(("100644 blob ", "100755 blob ")):
                return block("required_artifact_not_regular_retain")
        if _remote_head(repo, policy.review_ref) != head:
            return block("remote_commit_mismatch_retain")
        _git(repo, "fetch", "--no-tags", "origin", policy.review_ref)
        if _str(repo, "rev-parse", "FETCH_HEAD") != head:
            return block("remote_fetch_mismatch_retain")
        if _remote_head(repo, policy.review_ref) != head:
            return block("remote_advanced_retain")
        if (_str(repo, "rev-parse", "HEAD") != head or
                _git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")):
            return block("checkout_changed_retain")
        return GateResult(PublicationEvidence(policy.cycle, policy.base,
                          policy.blob, head, policy.review_ref, changed), "verified")
    except (OSError, ValueError, TypeError, AttributeError, UnicodeError,
            subprocess.SubprocessError):
        return block("git_or_policy_error_retain")
