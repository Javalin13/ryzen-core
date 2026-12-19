#!/usr/bin/env python3
"""Read-only R05 target reconciliation. Never installs, stops or wakes anything.

Use the exact reviewed PR #18 rehearse_host_transaction.py as manifest input.
Print only paths, hash fingerprints, metadata and classifications, no payloads.
A candidate match is source presence, not native runtime acceptance.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import stat

MANIFEST_SHA = "e4a9a85e2ae8042dbcd12d535b24d2d5baece47aeff795735d59635faf567658"
ROOTS = {
    "control": Path("/opt/ryz3n-prime-control"),
    "gateway": Path("/home/prime/.hermes/hermes-agent/gateway"),
}
LIMIT = 5_000_000


def manifest(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA:
        raise ValueError("reviewed manifest SHA256 mismatch")
    rows = [ast.literal_eval(node.value) for node in ast.parse(raw).body
            if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "MANIFEST" for t in node.targets)]
    if len(rows) != 1 or len(rows[0]) != 11:
        raise ValueError("unexpected manifest structure")
    return rows[0]


def fingerprint(raw):
    return {"sha256": hashlib.sha256(raw).hexdigest(),
            "git": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}


def snapshot(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid,
            st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def inspect_target(root, name, old, new):
    row = {"path": str(root / name), "old": old, "candidate_sha256": new}
    try:
        if root.resolve(strict=True) != root or not root.is_dir():
            raise ValueError("unqualified target directory")
        if not re.fullmatch(r"[a-zA-Z0-9_]+\.py", name):
            raise ValueError("invalid target name")
        path = root / name
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            row["state"] = "ORIGINAL" if old is None else "DRIFT"
            row["observed"] = "ABSENT"
            return row
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > LIMIT:
                raise ValueError("unexpected target type or size")
            raw = stream.read(LIMIT + 1)
            after = os.fstat(stream.fileno())
        if len(raw) > LIMIT or snapshot(before) != snapshot(after) or snapshot(after) != snapshot(path.lstat()):
            raise ValueError("target changed during observation")
        observed = fingerprint(raw)
        row.update(observed=observed, uid=after.st_uid, gid=after.st_gid,
                   mode=oct(stat.S_IMODE(after.st_mode)))
        if observed["sha256"] == new:
            row["state"] = "CANDIDATE"
        elif old is not None and observed.get(old.split(":", 1)[0]) == old.split(":", 1)[1]:
            row["state"] = "ORIGINAL"
        else:
            row["state"] = "DRIFT"
    except (OSError, ValueError) as exc:
        row.update(state="UNKNOWN", reason=type(exc).__name__)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_manifest", type=Path)
    args = parser.parse_args()
    rows = [inspect_target(ROOTS[group], name, old, new)
            for group, name, old, new in manifest(args.reviewed_manifest)]
    for row in rows:
        print(json.dumps(row, sort_keys=True))
    states = {row["state"] for row in rows}
    disposition = ("ALL_ORIGINAL" if states == {"ORIGINAL"} else
                   "ALL_CANDIDATE" if states == {"CANDIDATE"} else "RECONCILE_REQUIRED")
    print(json.dumps({"disposition": disposition, "targets": len(rows),
                      "installation_authorized": False, "runtime_qualified": False}))
    return 0 if disposition != "RECONCILE_REQUIRED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
