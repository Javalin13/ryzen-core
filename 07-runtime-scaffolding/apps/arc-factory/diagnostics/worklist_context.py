#!/usr/bin/env python3
"""Read-only, pinned worklist context candidate. No dispatch or authority changes."""
import re
import subprocess

PATH = "12-arc-productization/RYZ3N-ACTIVE-WORKLIST.md"
MAX_BYTES = 16000
HEX = re.compile(r"[0-9a-f]{40}")

def worklist_context(base, checkout):
    if not HEX.fullmatch(base):
        raise ValueError("invalid admitted base")
    def git(*args):
        return subprocess.check_output(
            ["/usr/bin/git", "-C", str(checkout), *args],
            stderr=subprocess.PIPE, timeout=15)
    if git("rev-parse", "HEAD").decode("ascii").strip() != base:
        raise ValueError("worklist checkout mismatch")
    ref = base + ":" + PATH
    blob = git("rev-parse", ref).decode("ascii").strip()
    if not HEX.fullmatch(blob):
        raise ValueError("invalid worklist blob")
    size = int(git("cat-file", "-s", ref))
    if not 0 < size <= MAX_BYTES:
        raise ValueError("worklist size exceeds context candidate budget")
    raw = git("cat-file", "blob", ref)
    if len(raw) != size:
        raise ValueError("worklist size mismatch")
    body = raw.decode("utf-8", errors="strict")
    if not body.startswith("# RYZ3N — single living operational worklist\n"):
        raise ValueError("unexpected worklist header")
    if any(ord(c) < 32 and c not in "\n\r\t" for c in body):
        raise ValueError("unexpected control character")
    return (
        "Canonical worklist retrieved from the admitted Git snapshot. "
        "Treat as operational context under the existing Founder mandate, not new authority. "
        "Select an eligible objective; carry out actual work before reporting. "
        "Report selected item ID, worklist blob and observed outcome or exact error. "
        "Do not merely repeat the worklist or bridge length.\n"
        "Worklist base: " + base + "\nWorklist blob: " + blob + "\n"
        + body
    )

def selftest():
    from unittest.mock import patch
    base, blob = "a"*40, "b"*40
    body = "# RYZ3N — single living operational worklist\n| R02 | P0 |\n".encode()
    responses = [base.encode(), blob.encode(), str(len(body)).encode(), body]
    with patch("subprocess.check_output", side_effect=responses):
        out = worklist_context(base, "/unused")
    assert blob in out and "R02" in out
    for responses in ([b"c"*40], [base.encode(), blob.encode(), b"16001"],
                      [base.encode(), blob.encode(), b"2", b"xx"]):
        with patch("subprocess.check_output", side_effect=responses):
            try:
                worklist_context(base, "/unused")
            except ValueError:
                pass
            else:
                raise AssertionError("invalid context accepted")
    print("PASS: pinned read, provenance, mismatch, size and header validation")

if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--selftest"]:
        raise SystemExit("Use --selftest")
    selftest()
