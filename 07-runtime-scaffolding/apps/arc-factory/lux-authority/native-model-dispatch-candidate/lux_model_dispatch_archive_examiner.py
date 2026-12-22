"""LUX read-only examination of root-archived qualification evidence, not live custody proof."""
from contextlib import closing
from pathlib import Path
import hashlib
import os
import sqlite3
import stat
import sys

ARCHIVE = Path("/var/lib/ryz3n-lux-authority/public/v6.40-native-model-dispatch")
FILES = {
    "native.sqlite3", "capture.sqlite3", "fixed-result.json", "transcript-proof.json",
    "service-journal.txt", "qualification_model_dispatch_contract.py", "lux_native_capture_gate.py",
    "lux_native_examiner.py", "lux_admission_examiner.py", "lux_model_dispatch_archive_examiner.py",
}

def check_protected(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022 or os.access(path, os.W_OK):
        raise SystemExit("Archive ownership or permissions differ: " + str(path))

if len(sys.argv) != 1 or os.getuid() != 995 or os.geteuid() != 995:
    raise SystemExit("Independent LUX identity required")
if Path(__file__).resolve().parent != ARCHIVE:
    raise SystemExit("Unexpected archive examiner location")
for parent in (ARCHIVE, *ARCHIVE.parents):
    check_protected(parent, directory=True)
check_protected(ARCHIVE / "evidence.sha256")
seen = set()
for line in (ARCHIVE / "evidence.sha256").read_text().splitlines():
    digest, name = line.split(maxsplit=1)
    if name not in FILES or name in seen:
        raise SystemExit("Archive manifest index differs")
    path = ARCHIVE / name
    check_protected(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit("Archive hash mismatch: " + name)
    seen.add(name)
if seen != FILES:
    raise SystemExit("Archive manifest incomplete")
for name in ("native.sqlite3", "capture.sqlite3"):
    if any(os.path.lexists(ARCHIVE / (name + suffix)) for suffix in ("-wal", "-shm", "-journal")):
        raise SystemExit("Unexpected archived database sidecar")
print("LUX_ARCHIVE_OWNERSHIP_AND_HASHES=PASS")

sys.path.insert(0, str(ARCHIVE))
from qualification_model_dispatch_contract import verify_snapshot, negative_snapshot_rehearsal
from lux_native_examiner import need, parse

raw = (ARCHIVE / "fixed-result.json").read_bytes().decode("utf-8")
reported = parse((ARCHIVE / "transcript-proof.json").read_text())
with closing(sqlite3.connect("file:" + str(ARCHIVE / "native.sqlite3") + "?mode=ro&immutable=1", uri=True)) as native, \
     closing(sqlite3.connect("file:" + str(ARCHIVE / "capture.sqlite3") + "?mode=ro&immutable=1", uri=True)) as cap:
    for db in (native, cap):
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        need(db.execute("PRAGMA integrity_check").fetchone() == ("ok",), "archive DB integrity differs")
    verified = verify_snapshot(native, cap, raw)
    need(reported == verified, "reported proof differs from recomputed archived proof")
    negative_snapshot_rehearsal(native, cap, raw)
    need(verify_snapshot(native, cap, raw) == verified, "archive proof changed during review")

journal = (ARCHIVE / "service-journal.txt").read_text()
for expected in ("ACTUAL_FIXED_SUBPROCESS_EXECUTION=PASS",
                 "HERMES_TERMINAL_BACKEND_EXECUTION=PASS",
                 "HERMES_MODEL_TOOLS_DISPATCH=PASS",
                 "NATIVE_ATOMIC_TRANSCRIPT_BATCH=PASS",
                 "CLOSED_NATIVE_TRANSCRIPT_CORRELATION=PASS",
                 "NATIVE_ADMISSION_ID=" + verified["admission_id"],
                 "TOOL_RESULT_SHA256=" + verified["result_sha256"]):
    need(expected in journal.splitlines(), "archived journal receipt marker missing")
print("LUX_EXAMINATION_UID=995")
print("LUX_NATIVE_ADMISSION_ID=" + verified["admission_id"])
print("LUX_CORRELATED_RESULT_SHA256=" + verified["result_sha256"])
print("LUX_NATIVE_TOOL_OCCURRENCE_UID=" + verified["native_tool_occurrence_uid"])
print("INDEPENDENT_LUX_ARCHIVE_EXAMINATION=PASS")
print("INDEPENDENT_LIVE_EXECUTION_CUSTODY=UNQUALIFIED")
print("HERMES_TERMINAL_BACKEND_EXECUTION=QUALIFICATION_REPORTED")
print("HERMES_MODEL_TOOLS_DISPATCH=QUALIFICATION_REPORTED")
print("MODEL_EXECUTION=NO")
print("NATIVE_RUNTIME_QUALIFIED=NO")
print("AUTOMATIC_WAKE_AUTHORIZED=NO")
