#!/usr/bin/env python3
"""Execute current Factory offline preflight and publish an evidence-only receipt."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from bridge_sync import REPO, RECEIPT, approved_remote, fetch_main, git, remote_head

ROOT = "07-runtime-scaffolding/apps/arc-factory"
PASS = "PASS: deterministic package, schema, manifest, shared imports, direct access defaults, identity continuity, native admission transaction, signed PRIME exchange, activation report dedupe and independent delivery, replay, MCP scope and media request"
LIMIT = "OFFLINE SOURCE ACCEPTANCE ONLY; live provisioning, billing and Owner authorization are separate."


def main():
    if os.geteuid() == 0:
        raise SystemExit("Run as PRIME, not root.")
    if not all(approved_remote(git(REPO, "remote", "get-url", *opts, "origin")) for opts in ((), ("--push",))):
        raise SystemExit("BLOCKED: unexpected origin")
    base = fetch_main()
    if base != remote_head():
        raise SystemExit("BLOCKED: remote changed; retry")
    source = git(REPO, "rev-parse", base + ":" + ROOT)
    marker = "FACTORY-OFFLINE-PREFLIGHT " + source
    existing = git(REPO, "show", base + ":" + RECEIPT)
    if "## " + marker + "\n" in existing:
        print("Existing receipt for exact Factory source tree; no duplicate publication.")
        return
    scratch = Path(tempfile.mkdtemp(prefix="prime-factory-preflight-"))
    work = scratch / "checkout"
    try:
        git(REPO, "worktree", "add", "--detach", str(work), base)
        if git(work, "status", "--porcelain"):
            raise RuntimeError("fresh worktree not clean")
        # No installation, no live provisioning, no service changes. Exclude
        # inherited credentials and Python path overrides from the test process.
        env = {"PATH": "/usr/bin:/bin", "HOME": str(scratch),
               "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
        try:
            result = subprocess.run(
                [sys.executable, "-B", ROOT + "/release_check.py"],
                cwd=work, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=180, check=False)
            rc = result.returncode
            raw = result.stdout
        except subprocess.TimeoutExpired as exc:
            rc = 124
            raw = exc.stdout or b""
        lines = raw.decode("utf-8", errors="replace").splitlines()
        passed = rc == 0 and PASS in lines and LIMIT in lines
        # Publish only known fixed success messages or bounded exception class
        # and line location; raw logs could contain private data.
        safe = [x for x in lines if x in (PASS, LIMIT)]
        if not passed:
            for x in lines:
                m = re.search(r'File "([^"]+)", line ([0-9]+)', x)
                if m:
                    name = Path(m.group(1)).name
                    if re.fullmatch(r"[A-Za-z0-9_.-]+[.]py", name):
                        safe.append("Trace location: " + name + ":" + m.group(2))
                m = re.match(r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception)):", x)
                if m:
                    safe.append("Exception class: " + m.group(1))
        if git(work, "status", "--porcelain"):
            raise RuntimeError("preflight modified checkout; do not publish from it")
        receipt = work / RECEIPT
        if not receipt.is_file() or receipt.is_symlink():
            raise RuntimeError("unexpected receipt path")
        with receipt.open("a", encoding="utf-8") as out:
            out.write("\n\n## " + marker + "\n\n"
                      + "Source commit: `" + base + "`\n\n"
                      + "Executed: `python3 -B " + ROOT + "/release_check.py`\n\n"
                      + "Exit status: " + str(rc) + "\n\n"
                      + "Result: " + ("PASS" if passed else "FAIL") + "\n\n"
                      + "Output SHA256: " + hashlib.sha256(raw).hexdigest() + "\n\n"
                      + "\n".join(safe[-20:]) + "\n\n"
                      + "Offline source acceptance only; no live ARC or privilege acceptance.\n")
        git(work, "add", "--", RECEIPT)
        if git(work, "diff", "--cached", "--name-only") != RECEIPT:
            raise RuntimeError("unexpected staged paths")
        git(work, "commit", "-m", "PRIME: publish actual Factory offline preflight result")
        published = git(work, "rev-parse", "HEAD")
        git(work, "push", "origin", "HEAD:refs/heads/main")
        verified = fetch_main()
        git(REPO, "merge-base", "--is-ancestor", published, verified)
        if marker not in git(REPO, "show", verified + ":" + RECEIPT):
            raise RuntimeError("remote preflight receipt absent")
        print("Verified remote preflight receipt:", published, "Result:", "PASS" if passed else "FAIL", "Exit:", rc)
    except Exception:
        print("BLOCKED: receipt not verified; preserved worktree:", work, file=sys.stderr)
        raise
    else:
        git(REPO, "worktree", "remove", str(work))
        scratch.rmdir()
        if not passed:
            raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise SystemExit("BLOCKED: Git operation failed; inspect safely without exposing secrets.")
