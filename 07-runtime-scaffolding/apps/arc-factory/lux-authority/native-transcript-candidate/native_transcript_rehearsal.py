"""Fresh controlled native transcript qualification; no model, Hermes terminal backend or production wake."""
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
WORK = Path("/var/lib/ryz3n-qualification/native-transcript")
NATIVE = WORK / "native.sqlite3"
CAPTURE = WORK / "capture.sqlite3"
RAW = WORK / "fixed-result.json"
PROOF = WORK / "transcript-proof.json"
FENCE = R / "claim-fence-candidate"
FIXED = R / "fixed-diagnostic-candidate"
TRANSCRIPT = R / "native-transcript-candidate"

if len(sys.argv) != 1 or os.getuid() != 994 or os.geteuid() != 994:
    raise SystemExit("Qualification identity or argument refusal")
if any(os.path.lexists(p) for p in (NATIVE, CAPTURE, RAW, PROOF)):
    raise SystemExit("Existing state refused")

# Verify the root-protected manifests before importing the reviewed candidates.
for manifest, expected in (
    ("native-claim-fence.sha256", {FENCE / "lux_native_protected_runtime.py"}),
    ("native-fixed-diagnostic.sha256", {FIXED / name for name in (
        "lux_fixed_diagnostic_executor.py", "diagnostic_child.py",
        "native_fixed_diagnostic.py")}),
    ("native-transcript.sha256", {TRANSCRIPT / name for name in (
        "qualification_transcript_contract.py", "native_transcript_rehearsal.py")}),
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

for path in (R / "hermes-source", R / "lux-authority", FENCE, FIXED, TRANSCRIPT):
    sys.path.insert(0, str(path))

import lux_native_protected_runtime as runtime
import lux_qualification_freshness as freshness
from lux_native_capture_gate import initialize, read_capture
from lux_native_examiner import sha, need, EvidenceRefused, verify_terminal
from lux_admission_examiner import reviewed_automation_identity
import qualification_transcript_contract as contract
from lux_fixed_diagnostic_executor import COMMAND, MARKER, OUTPUT, execute_fixed_diagnostic

from persistence.sqlite._registry import acquire, release
from persistence.sqlite.authority._runtime_ends import begin_runtime_epoch
from persistence.sqlite.authority._admission_store import (
    admit_session_input, claim_session_input, settle_session_input)
from persistence.sqlite.conversation._store.sessions import create_session
from persistence.sqlite.conversation._store.messages import append_messages_batch

need(Path(runtime.__file__).resolve() == FENCE / "lux_native_protected_runtime.py",
     "protected runtime selection differs")
freshness.initialize()
print("PROTECTED_FRESHNESS_INITIALIZED=PASS")

need((COMMAND, MARKER, OUTPUT) == (contract.COMMAND, contract.MARKER, contract.OUTPUT),
     "reviewed diagnostic and installed fixed executor differ")
slot = contract.reviewed_slot()
session, route, cycle, prompt = contract.SESSION, contract.ROUTE, contract.CYCLE, contract.PROMPT
args = dict(contract.ARGS)
identity = reviewed_automation_identity(route, cycle)
payload = contract.reviewed_payload()
ids = SimpleNamespace(task_id=session, turn_id=contract.TURN_ID,
                      session_id=session, tool_call_id=contract.CALL_ID)
holder = acquire(NATIVE)
claimed = None
settlement = "interrupted"
try:
    epoch = begin_runtime_epoch(holder, instance_id="qualification-transcript-V6.36")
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

        messages = [
            {"role": "user", "content": prompt, "display_metadata": dict(contract.META)},
            {"role": "assistant", "content": None,
             "tool_calls": [{"id": ids.tool_call_id, "type": "function",
                             "function": {"name": "terminal", "arguments": json.dumps(args)}}],
             "display_metadata": dict(contract.META)},
        ]
        print("QUALIFICATION_ASSISTANT_CALL_PREPARED=PASS")

        def invoke(name, effective):
            return execute_fixed_diagnostic(name, effective, ids)

        raw = runtime.protected_registry_dispatch("terminal", args, args, ids, invoke)
        need(json.loads(raw) == {"output": OUTPUT, "exit_code": 0, "error": None},
             "fixed diagnostic result differs")
        print("FIXED_DIAGNOSTIC_OUTPUT=" + MARKER)
        print("FIXED_DIAGNOSTIC_EXECUTION_UID=994")
        messages.append({"role": "tool", "content": raw, "tool_name": "terminal",
                         "tool_call_id": ids.tool_call_id, "display_metadata": dict(contract.META)})
        need(append_messages_batch(holder, session, messages) == 3,
             "exact native transcript batch did not persist")
        user_id, assistant_id, tool_id = (m["_row_id"] for m in messages)
        need(claimed["transcript_mark"] < user_id < assistant_id < tool_id,
             "native transcript row order differs")
        print("NATIVE_ATOMIC_TRANSCRIPT_BATCH=PASS")
        print("ACTUAL_CHILD_RESULT_PERSISTED=PASS")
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
    with runtime._native_db(runtime._config()) as native:
        verified = verify_terminal(native, session, slot.probe, after_message_id=claimed["transcript_mark"])
        need(verified["tool_result_sha256"] == sha(raw) and verified["tool_message_id"] == tool_id,
             "native transcript result differs before settlement")
    print("PRE_SETTLEMENT_TRANSCRIPT_CORRELATION=PASS")
    settlement = "completed"
finally:
    try:
        if type(claimed) is dict:
            settled = settle_session_input(
                holder, epoch=epoch, admission_id=claimed["admission_id"],
                generation=claimed["generation"], outcome=settlement)
            need(settled["status"] == "terminal" and settled["outcome"] == settlement,
                 "qualification settlement differs")
            print("NATIVE_ADMISSION_ID=" + settled["admission_id"])
            print("NATIVE_QUALIFICATION_SETTLEMENT=" + settlement)
    finally:
        release(holder)

with closing(sqlite3.connect("file:" + str(NATIVE) + "?mode=ro", uri=True)) as native, \
     closing(sqlite3.connect("file:" + str(CAPTURE) + "?mode=ro", uri=True)) as cap:
    for db in (native, cap):
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        need(db.execute("PRAGMA integrity_check").fetchone() == ("ok",), "database integrity differs")
    document = contract.verify_snapshot(native, cap, RAW.read_text())
    need(document["native"]["tool_message_id"] == tool_id, "closed transcript tool id differs")

fd = os.open(PROOF, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
with os.fdopen(fd, "wb") as stream:
    stream.write(json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    stream.flush()
    os.fsync(stream.fileno())
directory_fd = os.open(WORK, os.O_RDONLY | os.O_DIRECTORY)
try:
    os.fsync(directory_fd)
finally:
    os.close(directory_fd)
print("CLOSED_NATIVE_TRANSCRIPT_CORRELATION=PASS")
print("ADMISSION_PAYLOAD_SHA256=" + document["native"]["admission_payload_sha256"])
print("TOOL_RESULT_SHA256=" + document["native"]["tool_result_sha256"])
print("CAPTURE_PHASE=captured")
print("NO_NATIVE_WORKER_SIDE_EFFECTS=PASS")
print("ACTUAL_FIXED_SUBPROCESS_EXECUTION=PASS")
print("QUALIFICATION_GENERATED_TRANSCRIPT=YES")
print("HERMES_TERMINAL_BACKEND_EXECUTION=NO")
print("MODEL_EXECUTION=NO")
print("NATIVE_RUNTIME_QUALIFIED=NO")
print("AUTOMATIC_WAKE_AUTHORIZED=NO")
