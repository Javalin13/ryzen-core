#!/usr/bin/env python3
"""PRIME bridge receipt repair. No sudo, credentials, resets or force-pushes.

Run as PRIME from trusted reviewed source with the source commit as argument.
The original checkout is preserved; only a disposable worktree publishes a
minimal sanitized bridge receipt. A failed push is a blocker, not success.
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path("/home/prime/repos/ryzen-core")
EXPECTED_PATH = "/javalin13/ryzen-core"
RECEIPT = "FROM_PRIME.md"


def git(cwd, *args):
    return subprocess.check_output(
        ["git", "-C", str(cwd), *args], text=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        stderr=subprocess.PIPE, timeout=90).strip()


def approved_remote(url):
    if url.lower().startswith("git@github.com:"):
        return "/" + url.split(":", 1)[1].lower().removesuffix(".git") == EXPECTED_PATH
    u = urlsplit(url)
    return (u.scheme in ("https", "ssh") and u.hostname == "github.com"
            and u.path.lower().removesuffix(".git") == EXPECTED_PATH
            and not u.query and not u.fragment)


def remote_head():
    output = git(REPO, "ls-remote", "--exit-code", "origin", "refs/heads/main")
    parts = output.split()
    if len(parts) != 2 or parts[1] != "refs/heads/main" or not re.fullmatch(r"[0-9a-f]{40}", parts[0]):
        raise RuntimeError("unexpected remote main reference")
    return parts[0]


def fetch_main():
    git(REPO, "fetch", "--no-tags", "origin", "refs/heads/main")
    return git(REPO, "rev-parse", "FETCH_HEAD")


def main():
    if len(sys.argv) != 2 or not re.fullmatch(r"[0-9a-f]{40}", sys.argv[1]):
        raise SystemExit("Pass the reviewed bridge_sync.py source commit.")
    if os.geteuid() == 0:
        raise SystemExit("Run as PRIME, not root.")
    pin = sys.argv[1]
    if not approved_remote(git(REPO, "remote", "get-url", "origin")):
        raise SystemExit("BLOCKED: unexpected origin fetch URL")
    if not approved_remote(git(REPO, "remote", "get-url", "--push", "origin")):
        raise SystemExit("BLOCKED: unexpected origin push URL")
    local = git(REPO, "rev-parse", "HEAD")
    dirty = bool(git(REPO, "status", "--porcelain"))
    base = fetch_main()
    if base != remote_head():
        raise SystemExit("BLOCKED: remote changed during fetch; rerun")
    git(REPO, "merge-base", "--is-ancestor", pin, base)
    ahead, behind = git(REPO, "rev-list", "--left-right", "--count", local + "..." + base).split()
    print("Local HEAD:", local, "\nRemote main:", base, "\nLocal ahead/behind:", ahead, behind,
          "\nLocal checkout dirty:", dirty, flush=True)
    directive = git(REPO, "rev-parse", base + ":TO_PRIME.md")
    marker = "PRIME-BRIDGE-RECEIPT " + directive
    existing = git(REPO, "show", base + ":" + RECEIPT)
    if marker in existing:
        print("PASS: matching bridge receipt already on remote main")
        return
    scratch = Path(tempfile.mkdtemp(prefix="prime-bridge-review-"))
    work = scratch / "checkout"
    added = False
    try:
        git(REPO, "worktree", "add", "--detach", str(work), base)
        added = True
        receipt_path = work / RECEIPT
        if not receipt_path.is_file() or receipt_path.is_symlink():
            raise RuntimeError("unexpected receipt path")
        with receipt_path.open("a", encoding="utf-8") as out:
            out.write("\n\n## " + marker + "\n\n"
                      + "Remote directive base: `" + base + "`\n\n"
                      + "Reviewed bridge script: `" + pin + "`\n\n"
                      + "Original PRIME checkout HEAD: `" + local + "`\n\n"
                      + "Original ahead/behind: " + ahead + "/" + behind + "; dirty: " + str(dirty) + ".\n\n"
                      + "Bridge synchronization only. No privileged execution, Owner delivery, or runtime acceptance claimed.\n")
        git(work, "add", "--", RECEIPT)
        if git(work, "diff", "--cached", "--name-only") != RECEIPT:
            raise RuntimeError("unexpected staged paths")
        git(work, "commit", "-m", "PRIME: publish actual bridge synchronization receipt")
        published = git(work, "rev-parse", "HEAD")
        git(work, "push", "origin", "HEAD:refs/heads/main")
        verified = fetch_main()
        git(REPO, "merge-base", "--is-ancestor", published, verified)
        if marker not in git(REPO, "show", verified + ":" + RECEIPT):
            raise RuntimeError("remote receipt absent")
        if verified != remote_head():
            raise RuntimeError("remote changed during readback")
        print("PASS: actual non-force publication verified", published, "\nRemote main:", verified)
    except Exception:
        print("BLOCKED: publication not verified. Original checkout preserved; review scratch:", work, file=sys.stderr)
        raise
    else:
        if added:
            git(REPO, "worktree", "remove", str(work))
        scratch.rmdir()


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        # Git stderr may contain credentials; do not dump raw error output.
        raise SystemExit("BLOCKED: git operation failed; inspect safely without revealing secrets.")
    except subprocess.TimeoutExpired:
        raise SystemExit("BLOCKED: git operation timed out; no success claim.")
