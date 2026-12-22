"""Native Hermes model-tools dispatch qualification: synthetic assistant call, no provider or wake."""
from contextlib import closing
from contextvars import copy_context
from pathlib import Path
from types import SimpleNamespace
import hashlib
import importlib
import threading
import json
import os
import sqlite3
import sys

BASE = Path("/opt/ryz3n-qualification")
R = BASE / "runtime"
WORK = Path("/var/lib/ryz3n-qualification/native-model-dispatch")
NATIVE = WORK / "native.sqlite3"
CAPTURE = WORK / "capture.sqlite3"
RAW = WORK / "fixed-result.json"
PROOF = WORK / "transcript-proof.json"
FENCE = R / "native-terminal-candidate"
FIXED = R / "fixed-diagnostic-candidate"
TRANSCRIPT = R / "native-model-dispatch-candidate"

if len(sys.argv) != 1 or os.getuid() != 994 or os.geteuid() != 994:
    raise SystemExit("Qualification identity or argument refusal")
if any(os.path.lexists(p) for p in (NATIVE, CAPTURE, RAW, PROOF)):
    raise SystemExit("Existing state refused")

# Verify the root-protected manifests before importing the reviewed candidates.
for manifest, expected in (
    ("native-terminal.sha256", {FENCE / "lux_native_protected_runtime.py"}),
    ("native-fixed-diagnostic.sha256", {FIXED / name for name in (
        "lux_fixed_diagnostic_executor.py", "diagnostic_child.py",
        "native_fixed_diagnostic.py")}),
    ("native-model-dispatch.sha256", {TRANSCRIPT / name for name in (
        "qualification_model_dispatch_contract.py", "native_model_dispatch_rehearsal.py")}),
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

# A private, empty profile; no production profile, provider, or tool credentials.
for key, value in {
    "HOME": str(WORK / "home"), "HERMES_HOME": str(WORK / "hermes-home"),
    "TMPDIR": str(WORK / "tmp"), "BASH_ENV": "/dev/null", "ENV": "/dev/null",
}.items():
    os.environ[key] = value
for path in (R / "hermes-source", R / "lux-authority", FIXED, TRANSCRIPT, FENCE):
    sys.path.insert(0, str(path))

import lux_native_protected_runtime as runtime
import lux_qualification_freshness as freshness
from lux_native_capture_gate import initialize, read_capture
from lux_native_examiner import sha, need, EvidenceRefused, verify_terminal
from lux_admission_examiner import reviewed_automation_identity
import qualification_model_dispatch_contract as contract
from lux_fixed_diagnostic_executor import COMMAND, MARKER, OUTPUT, _identity_and_source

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
    epoch = begin_runtime_epoch(holder, instance_id="qualification-transcript-V6.40")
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

        # Use the actual pinned Hermes tool registry, normal native approval path,
        # native foreground hooks and LocalEnvironment. No forced approvals.
        from tools.terminal_scope import (
            build_profile_terminal_scope, set_terminal_scope, reset_terminal_scope,
        )
        model_path = R / "hermes-source/model_tools.py"
        need(hashlib.sha256(model_path.read_bytes()).hexdigest() ==
             "9c17b069ef28de131c2f4e8e4be78d198c376181570409fc2ac9e21e6cf3a727",
             "native protected model-tools source differs")
        model_tools = importlib.import_module("model_tools")
        from hermes_cli.middleware import run_tool_execution_middleware
        terminal = importlib.import_module("tools.terminal_tool")
        from tools.registry import registry
        from tools.environments.local import LocalEnvironment
        from tools.environments.base import BaseEnvironment
        from tools.terminal_tool_result import finalize_foreground_result
        _identity_and_source()
        need(Path(model_tools.__file__).resolve() == model_path,
             "native protected model-tools module identity differs")
        need(Path(terminal.__file__).resolve() == R / "hermes-source/tools/terminal_tool.py",
             "native terminal module identity differs")
        need(registry.get_entry("terminal").handler is terminal._handle_terminal,
             "native terminal registration differs")
        workdir = str(WORK / "terminal-work")
        policy = build_profile_terminal_scope(WORK / "hermes-home", env_overlay={
            "TERMINAL_ENV": "local", "TERMINAL_CWD": workdir,
            "TERMINAL_TIMEOUT": "15", "TERMINAL_LOCAL_PERSISTENT": "false",
            "TERMINAL_PERSISTENT_SHELL": "false",
        })
        need(policy.get("TERMINAL_ENV") == "local"
             and policy.get("TERMINAL_CWD") == workdir
             and policy.get("TERMINAL_LOCAL_PERSISTENT") == "false",
             "qualification scope differs")
        observed = []
        def observe(frame, event, _arg):
            if event != "call":
                return
            code, local = frame.f_code, frame.f_locals
            if code is model_tools.handle_function_call.__code__:
                need(local["function_name"] == "terminal" and local["function_args"] == args
                     and all(local[k] == value for k, value in vars(ids).items())
                     and local["skip_pre_tool_call_hook"] is False
                     and local["skip_tool_request_middleware"] is False
                     and local["skip_tool_execution_middleware"] is False,
                     "model-tools call identity or middleware options differ")
                observed.append("model-tools")
            elif code is model_tools._apply_request_middleware.__code__:
                need(local["function_name"] == "terminal", "native request middleware differs")
                observed.append("request-middleware")
            elif code is model_tools._pre_dispatch_guards.__code__:
                need(local["function_name"] == "terminal" and local["skip_pre_tool_call_hook"] is False,
                     "native pre-dispatch guards differ")
                observed.append("pre-dispatch-guards")
            elif code is model_tools._execute_tool.__code__:
                need(local["function_name"] == "terminal" and local["function_args"] == args
                     and local["original_args"] == args
                     and local["skip_tool_execution_middleware"] is False,
                     "native model execution dispatch differs")
                observed.append("execute-tool")
            elif code is run_tool_execution_middleware.__code__:
                need(local["tool_name"] == "terminal" and local["args"] == args
                     and local["context"].get("original_args") == args,
                     "native execution middleware differs")
                observed.append("execution-middleware")
            elif code is type(registry).dispatch.__code__:
                need(local["name"] == "terminal" and local["args"] == args,
                     "native registry invocation differs")
                observed.append("registry")
            elif code is terminal._run_approval_guards.__code__:
                need(local["command"] == COMMAND and local["force"] is False
                     and local["env_type"] == "local", "approval boundary differs")
                observed.append("approval")
            elif code is terminal._acquire_env.__code__:
                plan = local["plan"]
                need(plan.env_type == "local" and plan.cwd == workdir
                     and plan.effective_timeout == 15
                     and not plan.config["local_persistent"], "real environment plan differs")
                observed.append("local-plan")
            elif code is terminal._run_foreground.__code__:
                need(type(local["env"]) is LocalEnvironment
                     and local["command"] == COMMAND, "native foreground backend differs")
                observed.append("foreground")
            elif code is BaseEnvironment.execute.__code__ and local.get("command") == COMMAND:
                need(type(local["self"]) is LocalEnvironment and local["cwd"] == workdir,
                     "native execution cwd/backend differs")
                observed.append("execute")
            elif code is LocalEnvironment._run_bash.__code__ and COMMAND in local.get("cmd_string", ""):
                observed.append("native-shell")
            elif code is finalize_foreground_result.__code__:
                need(local["command"] == COMMAND and local["env_type"] == "local",
                     "native result finalizer differs")
                observed.append("finalize")
        def invoke(name, effective, *, expect_success=True):
            need(name == "terminal" and effective == args, "native diagnostic invocation differs")
            token = set_terminal_scope(policy, profile_home=WORK / "hermes-home")
            old_profile = sys.getprofile()
            old_thread_profile = threading.getprofile()
            try:
                config = terminal._get_env_config()
                need(config["env_type"] == "local" and config["cwd"] == workdir
                     and config["local_persistent"] is False, "native scoped configuration differs")
                sys.setprofile(observe)
                threading.setprofile(observe)
                actual = model_tools.handle_function_call(
                    name, effective, **vars(ids), enabled_tools=["terminal"],
                    enabled_toolsets=["terminal"], skip_pre_tool_call_hook=False,
                    skip_tool_request_middleware=False, skip_tool_execution_middleware=False)
            finally:
                sys.setprofile(old_profile)
                threading.setprofile(old_thread_profile)
                reset_terminal_scope(token)
            if expect_success:
                need(all(observed.count(x) == 1 for x in (
                     "model-tools", "request-middleware", "pre-dispatch-guards",
                     "execute-tool", "execution-middleware", "registry",
                     "approval", "local-plan", "foreground", "execute", "native-shell", "finalize")),
                     "actual model-tools and terminal path was not observed exactly once: " + repr(observed))
                print("NATIVE_MODEL_TO_TERMINAL_PATH=" + ",".join(observed))
            return actual

        raw = invoke("terminal", args)
        need(json.loads(raw) == {"output": OUTPUT, "exit_code": 0, "error": None},
             "native terminal diagnostic result differs")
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
        print("ACTUAL_NATIVE_TERMINAL_RESULT_PERSISTED=PASS")
        try:
            repeat = invoke("terminal", args, expect_success=False)
        except EvidenceRefused:
            pass
        else:
            need(type(repeat) is str and bool(json.loads(repeat).get("error")),
                 "duplicate native dispatcher call not refused")
        need(observed.count("registry") == 1 and observed.count("native-shell") == 1,
             "duplicate reached the registry or terminal backend")
        print("SECOND_EXECUTION_REFUSED=PASS")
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
             "durable capture differs from actual native terminal result")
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
    need(RAW.read_bytes() == raw.encode("utf-8"), "raw native terminal result differs")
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
print("HERMES_TERMINAL_BACKEND_EXECUTION=PASS")
print("HERMES_MODEL_TOOLS_DISPATCH=PASS")
print("MODEL_EXECUTION=NO")
print("NATIVE_RUNTIME_QUALIFIED=NO")
print("AUTOMATIC_WAKE_AUTHORIZED=NO")
