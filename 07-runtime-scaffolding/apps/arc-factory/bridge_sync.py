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



def master_bridge():
    """Deterministic master transport; never execute directive text."""
    import argparse
    import hashlib
    parser = argparse.ArgumentParser(description="Canonical master bridge transport")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("read", help="Fetch and emit the exact current TO_PRIME document")
    pub = sub.add_parser("publish", help="Publish a reviewed public-safe execution report from stdin")
    pub.add_argument("--base", required=True)
    pub.add_argument("--blob", required=True)
    pub.add_argument("--id", required=True)
    pub.add_argument("--status", required=True, choices=["GREEN", "AMBER", "RED", "BLOCKED"])
    args = parser.parse_args()
    if os.geteuid() == 0:
        raise SystemExit("Run as PRIME, not root.")
    for extra in ([], ["--push"]):
        if not approved_remote(git(REPO, "remote", "get-url", *extra, "origin")):
            raise SystemExit("BLOCKED: unexpected origin URL")
    head = fetch_main()
    if head != remote_head():
        raise SystemExit("BLOCKED: remote advanced during fetch; retry")
    if args.action == "read":
        blob = git(REPO, "rev-parse", head + ":TO_PRIME.md")
        print("CONSUMED_BASE=" + head + " TO_PRIME_BLOB=" + blob, file=sys.stderr, flush=True)
        raw = subprocess.check_output(
            ["git", "-C", str(REPO), "show", head + ":TO_PRIME.md"],
            stderr=subprocess.PIPE, timeout=90)
        sys.stdout.buffer.write(raw)
        return
    if not all(re.fullmatch(r"[0-9a-f]{40}", value) for value in (args.base, args.blob)):
        raise SystemExit("BLOCKED: full consumed commit and blob required")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args.id):
        raise SystemExit("BLOCKED: invalid report ID")
    git(REPO, "merge-base", "--is-ancestor", args.base, head)
    if git(REPO, "rev-parse", args.base + ":TO_PRIME.md") != args.blob:
        raise SystemExit("BLOCKED: consumed commit/blob mismatch")
    raw = sys.stdin.buffer.read(131073)
    if not raw or len(raw) > 131072:
        raise SystemExit("BLOCKED: nonempty reviewed report, maximum 128 KiB, required")
    body = raw.decode("utf-8").strip()
    if not body or any(ord(c) < 32 and c not in "\n\r\t" for c in body):
        raise SystemExit("BLOCKED: invalid report text")
    if re.search(r"(?im)^## MASTER-EXECUTION-RECEIPT ", body):
        raise SystemExit("BLOCKED: reserved receipt heading in report")
    # Caller must review content for public GitHub; never pipe raw logs or Owner data.
    digest = hashlib.sha256((args.status + "\n" + body).encode("utf-8")).hexdigest()
    marker = "## MASTER-EXECUTION-RECEIPT " + args.base + " " + args.id
    receipt = ("\n\n" + marker + "\n\n"
               + "Consumed commit: " + args.base + "\n"
               + "Consumed TO_PRIME blob: " + args.blob + "\n"
               + "Disposition: " + args.status + "\n"
               + "Report SHA256: " + digest + "\n\n" + body + "\n")
    for attempt in range(3):
        head = fetch_main()
        git(REPO, "merge-base", "--is-ancestor", args.base, head)
        prior = git(REPO, "show", head + ":" + RECEIPT)
        headings = prior.splitlines()
        if marker in headings:
            start = headings.index(marker)
            # Correlate the hash with this exact receipt, not another report.
            if "Report SHA256: " + digest not in headings[start:start + 7]:
                raise SystemExit("BLOCKED: report ID already exists with different content")
            if head != remote_head():
                continue
            print("VERIFIED_REMOTE_MAIN=" + head + " REPORT_SHA256=" + digest)
            return
        scratch = Path(tempfile.mkdtemp(prefix="prime-master-report-"))
        work = scratch / "checkout"
        added = False
        try:
            git(REPO, "worktree", "add", "--detach", str(work), head)
            added = True
            target = work / RECEIPT
            if not target.is_file() or target.is_symlink():
                raise RuntimeError("unexpected receipt path")
            with target.open("a", encoding="utf-8") as out:
                out.write(receipt)
            git(work, "add", "--", RECEIPT)
            if git(work, "diff", "--cached", "--name-only") != RECEIPT:
                raise RuntimeError("unexpected staged paths")
            git(work, "commit", "-m", "PRIME: publish correlated master execution report")
            published = git(work, "rev-parse", "HEAD")
            try:
                git(work, "push", "origin", "HEAD:refs/heads/main")
            except subprocess.CalledProcessError:
                # A concurrent write may require reappending on the latest remote.
                # Never force-push or overwrite another report.
                if remote_head() == head:
                    raise
                continue
            verified = fetch_main()
            git(REPO, "merge-base", "--is-ancestor", published, verified)
            if receipt.strip() not in git(REPO, "show", verified + ":" + RECEIPT):
                raise RuntimeError("remote report readback failed")
            print("PUBLISHED_COMMIT=" + published + " VERIFIED_REMOTE_MAIN=" + verified
                  + " REPORT_SHA256=" + digest)
            return
        finally:
            if added:
                git(REPO, "worktree", "remove", str(work))
            scratch.rmdir()
    raise SystemExit("BLOCKED: concurrent publication; retry same report ID and content")


if __name__ == "__main__":
    try:
        if len(sys.argv) > 1 and sys.argv[1] in ('read', 'publish'):
            master_bridge()
        else:
            main()
    except subprocess.CalledProcessError:
        # Git stderr may contain credentials; do not dump raw error output.
        raise SystemExit("BLOCKED: git operation failed; inspect safely without revealing secrets.")
    except subprocess.TimeoutExpired:
        raise SystemExit("BLOCKED: git operation timed out; no success claim.")
