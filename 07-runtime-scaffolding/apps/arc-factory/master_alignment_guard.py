"""Model-independent freshness gate for the existing RYZ3N Mission Controller.

This module is a read-only pre-action check, not an authority grant or dispatcher.
The caller must supply a trusted, independently reviewed mission scope and pinned
source; never derive the approval from model text or an unreviewed bridge message.
No owner data, tool execution, Git write, checkout reset or privilege change.
"""
from dataclasses import dataclass
import hashlib
import re
import subprocess
from pathlib import PurePosixPath
from urllib.parse import urlsplit

HEX = re.compile(r"[0-9a-f]{40}")
BRIDGE_PATHS = ("TO_PRIME.md", "FROM_PRIME.md")


@dataclass(frozen=True)
class Snapshot:
    head: str
    blobs: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


def _valid_path(path):
    p = PurePosixPath(path)
    return bool(path and not p.is_absolute() and ".." not in p.parts
                and ":" not in path and "\\" not in path
                and not any(ord(c) < 32 for c in path))


def _valid_snapshot(snapshot):
    if not HEX.fullmatch(snapshot.head):
        return False
    paths = [p for p, _ in snapshot.blobs]
    return (len(paths) == len(set(paths))
            and set(BRIDGE_PATHS) <= set(paths)
            and all(_valid_path(p) and HEX.fullmatch(b)
                    for p, b in snapshot.blobs))


def _approved_remote(url):
    if url.startswith("git@github.com:"):
        return url.split(":", 1)[1].lower().removesuffix(".git") == "javalin13/ryzen-core"
    u = urlsplit(url)
    return (u.scheme == "https" and u.hostname == "github.com"
            and u.path.lower().removesuffix(".git") == "/javalin13/ryzen-core"
            and not u.query and not u.fragment)


def _git(repo, *args):
    import os
    result = subprocess.run(
        ["git", "-C", str(repo), *args], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=30, check=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    return result.stdout


def _head(repo):
    parts = _git(repo, "ls-remote", "--exit-code", "origin", "refs/heads/main").decode().split()
    if len(parts) != 2 or parts[1] != "refs/heads/main" or not HEX.fullmatch(parts[0]):
        raise RuntimeError("invalid authoritative remote")
    return parts[0]


def capture(repo, paths=BRIDGE_PATHS):
    """Fetch current canonical main, hash actual bytes, verify stable remote head."""
    paths = tuple(paths)
    if len(paths) != len(set(paths)) or not set(BRIDGE_PATHS) <= set(paths):
        raise ValueError("bridge paths required")
    if not all(_valid_path(p) for p in paths):
        raise ValueError("invalid source path")
    url = _git(repo, "remote", "get-url", "origin").decode().strip()
    if not _approved_remote(url):
        raise RuntimeError("unexpected source remote")
    _git(repo, "fetch", "--no-tags", "origin", "refs/heads/main")
    head = _git(repo, "rev-parse", "FETCH_HEAD").decode().strip()
    if not HEX.fullmatch(head) or head != _head(repo):
        raise RuntimeError("remote changed during capture")
    entries = []
    for path in sorted(paths):
        raw = _git(repo, "show", head + ":" + path)
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if blob != _git(repo, "rev-parse", head + ":" + path).decode().strip():
            raise RuntimeError("source blob mismatch")
        entries.append((path, blob))
    if head != _head(repo):
        raise RuntimeError("remote advanced during source verification")
    return Snapshot(head, tuple(entries))


def evaluate(reviewed, current, *, operation, approved_operations, ancestry_verified):
    """Pure fail-closed decision. The trusted controller supplies bounded authority.

    Unrelated main commits do not invalidate identical reviewed source. A changed
    directive, receipt, required implementation blob or unknown lineage does.
    A fresh snapshot cannot confer authorization for an unapproved operation.
    """
    if not _valid_snapshot(reviewed) or not _valid_snapshot(current):
        return Decision(False, "invalid source evidence")
    if not operation or operation not in approved_operations:
        return Decision(False, "operation outside reviewed mission scope")
    if ancestry_verified is not True:
        return Decision(False, "source lineage not verified")
    before, after = dict(reviewed.blobs), dict(current.blobs)
    if before.keys() != after.keys():
        return Decision(False, "reviewed source set changed")
    changed = [p for p in sorted(before) if before[p] != after[p]]
    if changed:
        return Decision(False, "reviewed source advanced: " + ", ".join(changed))
    return Decision(True, "reviewed operation and source freshness matched")


def before_action(repo, reviewed, *, operation, approved_operations):
    """Call immediately before an already authorized, bounded material operation.

    Never use a true decision as permission to run arbitrary commands. Existing
    tool policy, approvals and isolation still apply. In-flight external effects
    cannot be rolled back by this gate; re-check between bounded effects.
    """
    try:
        if not _valid_snapshot(reviewed):
            return Decision(False, "invalid reviewed source")
        current = capture(repo, tuple(p for p, _ in reviewed.blobs))
        _git(repo, "merge-base", "--is-ancestor", reviewed.head, current.head)
        if current.head != _head(repo):
            return Decision(False, "remote advanced before action")
        return evaluate(reviewed, current, operation=operation,
                        approved_operations=approved_operations, ancestry_verified=True)
    except Exception:
        return Decision(False, "fresh authoritative source unavailable")


def selftest():
    from unittest.mock import patch
    a, b, c, d = (ch * 40 for ch in "abcd")
    baseline = Snapshot(a, (("TO_PRIME.md", b), ("FROM_PRIME.md", c), ("reviewed.py", d)))
    def check(s, op="bounded", lineage=True):
        return evaluate(baseline, s, operation=op, approved_operations=("bounded",), ancestry_verified=lineage)
    assert check(baseline).allowed
    assert check(Snapshot(d, baseline.blobs)).allowed
    for target in ("TO_PRIME.md", "FROM_PRIME.md", "reviewed.py"):
        changed = Snapshot(d, tuple((p, a if p == target else v) for p, v in baseline.blobs))
        assert not check(changed).allowed
    assert not check(baseline, "unreviewed").allowed
    assert not check(baseline, lineage=False).allowed
    assert not check(Snapshot(a, (("TO_PRIME.md", b),))).allowed
    with patch(__name__ + ".capture", side_effect=TimeoutError):
        assert not before_action(".", baseline, operation="bounded", approved_operations=("bounded",)).allowed
    with patch(__name__ + ".capture", return_value=baseline), patch(__name__ + "._git", return_value=b""), patch(__name__ + "._head", return_value=d):
        assert not before_action(".", baseline, operation="bounded", approved_operations=("bounded",)).allowed
    print("PASS: alignment gate — 10 checks; no network or external actions")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--selftest"]:
        raise SystemExit("Use --selftest; live invocation is through the trusted Mission Controller.")
    selftest()
