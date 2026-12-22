"""One fresh isolated native claim and one real fixed diagnostic subprocess.

No wake, model, Hermes terminal backend, transcript publication or production access.
"""
from contextlib import closing
from contextvars import copy_context
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import os
import sqlite3
import sys

BASE = Path("/opt/ryz3n-qualification")
R = BASE / "runtime"
WORK = Path("/var/lib/ryz3n-qualification/fixed-diagnostic")
NATIVE = WORK / "native.sqlite3"
CAPTURE = WORK / "capture.sqlite3"
RAW = WORK / "fixed-result.json"
FENCE = R / "claim-fence-candidate"
FIXED = R / "fixed-diagnostic-candidate"

if len(sys.argv) != 1 or os.getuid() != 994 or os.geteuid() != 994:
    raise SystemExit("Qualification identity or argument refusal")
if any(os.path.lexists(p) for p in (NATIVE, CAPTURE, RAW)):
    raise SystemExit("Existing state refused")

# Verify the root-protected manifests before importing the reviewed candidates.
for manifest, expected in (
    ("native-claim-fence.sha256", {FENCE / "lux_native_protected_runtime.py"}),
    ("native-fixed-diagnostic.sha256", {FIXED / name for name in (
        "lux_fixed_diagnostic_executor.py", "diagnostic_child.py",
        "native_fixed_diagnostic.py")}),
):
    seen = set()
    for line in (BASE / "config" / manifest).read_text().splitlines():
        digest, raw = line.split(maxsplit=1)
        path = Path(raw.lstrip("*"))
        if not path.is_absolute():
            path = R / path
        if path in expected:
            if path in seen or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise SystemExit("Protected source mismatch")
            seen.add(path)
    if seen != expected:
        raise SystemExit("Protected source manifest incomplete")
print("FIXED_CANDIDATE_STARTUP_INTEGRITY=PASS")

for path in (R / "hermes-source", R / "lux-authority", FENCE, FIXED):
    sys.path.insert(0, str(path))

import lux_native_protected_runtime as runtime
import lux_qualification_freshness as freshness
from lux_native_capture_gate import SlotReview, initialize, read_capture
from lux_native_examiner import ReviewedProbe, arguments_sha256, sha, need, EvidenceRefused
from lux_admission_examiner import reviewed_automation_identity, canonical_digest
from lux_fixed_diagnostic_executor import COMMAND, MARKER, OUTPUT, execute_fixed_diagnostic

from persistence.sqlite._registry import acquire, release
from persistence.sqlite.authority._runtime_ends import begin_runtime_epoch
from persistence.sqlite.authority._admission_store import (
    admit_session_input, claim_session_input, settle_session_input)
from persistence.sqlite.conversation._store.sessions import create_session

need(Path(runtime.__file__).resolve() == FENCE / "lux_native_protected_runtime.py",
     "protected runtime selection differs")
freshness.initialize()
print("PROTECTED_FRESHNESS_INITIALIZED=PASS")

session = "qualification-fixed-diagnostic"
route = "route:qualification-fixed-diagnostic"
cycle = "mission-" + sha("RYZ3N V6.35 fixed diagnostic rehearsal")[:32]
prompt = "Isolated qualification: reviewed fixed diagnostic only."
source = {"fixture": "qualification"}
provenance = {"fixture": "fixed-diagnostic"}
args = {"command": COMMAND}
slot = SlotReview(
    sha("RYZ3N-V6.35-QUALIFICATION-ONLY"), 0, route, cycle, session, 1, 1,
    sha(prompt), canonical_digest(source), canonical_digest(provenance),
    ReviewedProbe(MARKER, sha(COMMAND), arguments_sha256(args), OUTPUT))

identity = reviewed_automation_identity(route, cycle)
payload = {"text": prompt, "native_text_v1": {
    "source": source, "route": route, "timestamp": "1970-01-01T00:00:00+00:00",
    "event": {"message_id": identity}, "provenance": provenance,
    "automation": {"identity": identity, "owner": session}}}

ids = SimpleNamespace(task_id=session, turn_id="qualification-fixed-turn",
                      session_id=session, tool_call_id="qualification-fixed-call")
holder = acquire(NATIVE)
claimed = None
try:
    epoch = begin_runtime_epoch(holder, instance_id="qualification-fixed-V6.35")
    need(epoch == slot.epoch, "fresh native epoch required")
    create_session(holder, session, "local")
    with closing(sqlite3.connect(CAPTURE)) as cap:
        initialize(cap)
    runtime.configure(runtime.RuntimeConfiguration(slot, NATIVE, CAPTURE))

    queued, created = admit_session_input(
        holder, epoch=epoch, principal_id="automation:" + route,
        session_id=session, request_id=identity, payload=payload, intent="queue")
    runtime.capture_queue(queued, created=created)
    claimed = claim_session_input(holder, epoch=epoch, session_id=session)
    need(type(claimed) is dict and claimed["generation"] == slot.generation,
         "actual native claim differs")
    runtime.capture_claim(claimed)
    print("ACTUAL_NATIVE_QUEUE_AND_CLAIM=PASS")

    with runtime.claimed_turn_scope(claimed):
        runtime.protected_gateway_model_route(session)
        runtime.protected_model_entry(session)
        runtime.protected_single_batch([object()])
        runtime.protected_entry("terminal", args, **vars(ids))
        need(freshness.require_fresh_dispatch("terminal", args, **vars(ids)) is True,
             "protected freshness refused fixed diagnostic")

        def invoke(name, effective):
            return execute_fixed_diagnostic(name, effective, ids)

        raw = runtime.protected_registry_dispatch("terminal", args, args, ids, invoke)
        need(json.loads(raw) == {"output": OUTPUT, "exit_code": 0, "error": None},
             "fixed diagnostic result differs")
        print("FIXED_DIAGNOSTIC_OUTPUT=" + MARKER)
        print("FIXED_DIAGNOSTIC_EXECUTION_UID=994")
        try:
            runtime.protected_registry_dispatch("terminal", args, args, ids, invoke)
        except EvidenceRefused:
            print("SECOND_EXECUTION_REFUSED=PASS")
        else:
            raise RuntimeError("duplicate fixed process authorization")
        stale = copy_context()

    try:
        stale.run(runtime.protected_entry, "terminal", args, **vars(ids))
    except EvidenceRefused:
        print("CLAIM_CONTEXT_REVOCATION=PASS")
    else:
        raise RuntimeError("stale claim authorization")

    with closing(sqlite3.connect(CAPTURE)) as cap:
        proof = read_capture(cap, slot)
        need(proof.call_id == ids.tool_call_id and proof.result_sha256 == sha(raw),
             "durable capture differs from actual adapter result")
    fd = os.open(RAW, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw.encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    directory_fd = os.open(WORK, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    need(RAW.read_bytes() == raw.encode("utf-8"), "raw adapter result differs")
    print("DURABLE_RAW_RESULT_STORAGE=PASS")
    print("DURABLE_FIXED_RESULT_CAPTURE=PASS")
    print("CAPTURE_RESULT_SHA256=" + proof.result_sha256)
finally:
    try:
        if type(claimed) is dict:
            settled = settle_session_input(
                holder, epoch=epoch, admission_id=claimed["admission_id"],
                generation=claimed["generation"], outcome="interrupted")
            need(settled["status"] == "terminal" and settled["outcome"] == "interrupted",
                 "qualification settlement differs")
            print("NATIVE_ADMISSION_ID=" + settled["admission_id"])
            print("NATIVE_SETTLEMENT=interrupted")
    finally:
        release(holder)

with closing(sqlite3.connect("file:" + str(NATIVE) + "?mode=ro", uri=True)) as native:
    native.execute("PRAGMA query_only=ON")
    need(native.execute("PRAGMA integrity_check").fetchone() == ("ok",),
         "native database integrity differs")
    need(native.execute("SELECT status,outcome FROM session_admissions WHERE admission_id=?",
                        (claimed["admission_id"],)).fetchone() == ("terminal", "interrupted"),
         "persisted settlement differs")
    for table in ("messages", "worker_executions", "worker_receipts"):
        need(native.execute("SELECT count(*) FROM " + table).fetchone() == (0,),
             "unexpected native side effects: " + table)
with closing(sqlite3.connect("file:" + str(CAPTURE) + "?mode=ro", uri=True)) as cap:
    need(cap.execute("PRAGMA integrity_check").fetchone() == ("ok",),
         "capture database integrity differs")
    need(cap.execute("SELECT phase,call_id,result_sha256 FROM native_capture").fetchall()
         == [("captured", ids.tool_call_id, sha(raw))], "persisted capture differs")

need(RAW.read_bytes() == raw.encode("utf-8"), "persisted raw result differs")
print("CAPTURE_PHASE=captured")
print("NATIVE_AND_CAPTURE_INTEGRITY=PASS")
print("NO_NATIVE_TRANSCRIPT_OR_WORKER_SIDE_EFFECTS=PASS")
print("ACTUAL_FIXED_SUBPROCESS_EXECUTION=PASS")
print("HERMES_TERMINAL_BACKEND_EXECUTION=NO")
print("MODEL_EXECUTION=NO")
print("NATIVE_RUNTIME_QUALIFIED=NO")
print("AUTOMATIC_WAKE_AUTHORIZED=NO")
