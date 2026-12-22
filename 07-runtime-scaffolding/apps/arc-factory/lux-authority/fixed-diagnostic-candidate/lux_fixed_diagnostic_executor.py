"""Fixed, non-shell qualification executor. Not a Hermes terminal backend."""
import json
import os
from pathlib import Path
import stat
import subprocess

import lux_native_protected_runtime as runtime
from lux_native_capture_gate import _observe_phase, _row
from lux_native_examiner import need

ROOT = Path("/opt/ryz3n-qualification/runtime")
PYTHON = ROOT / "hermes-venv/bin/python"
CHILD = ROOT / "fixed-diagnostic-candidate/diagnostic_child.py"
ARGV = (str(PYTHON), "-I", "-B", "-S", str(CHILD))
COMMAND = " ".join(ARGV)
MARKER = "RYZ3N_V6_35_FIXED_DIAGNOSTIC"
OUTPUT = MARKER + "\nUID=994"


def _identity_and_source():
    need(os.getuid() == 994 and os.geteuid() == 994, "qualification identity differs")
    for path in (PYTHON.resolve(strict=True), CHILD):
        info = path.lstat()
        need(stat.S_ISREG(info.st_mode) and info.st_uid == 0
             and not info.st_mode & 0o022, "fixed executor source boundary differs")
    need(not CHILD.is_symlink(), "fixed child symlink refused")


def _reserved_fence(command, ids):
    config, active = runtime._config(), runtime._active_claim()
    budget = runtime._active_budget(command, ids.task_id, ids.session_id)
    need(budget.ids == active.ids and budget.ids.tool_call_id == ids.tool_call_id,
         "fixed registry identity differs")
    with runtime._native_db(config) as native, runtime._capture_db(config) as capture:
        capture.execute("PRAGMA query_only=ON")
        capture.execute("BEGIN")
        need(native.execute("SELECT epoch FROM runtime_epoch WHERE singleton=1").fetchall()
             == [(config.slot.epoch,)], "current authority epoch differs before child")
        admission, payload_sha, _, mark = _observe_phase(
            native, config.slot, active.record, "started")
        row = _row(capture, config.slot)
        need((admission.admission_id, admission.seq) == (active.turn.admission_id, active.turn.seq)
             and row[1:3] == (active.turn.admission_id, active.turn.seq)
             and row[3:6] == ("reserved", ids.tool_call_id, None)
             and type(row[6]) is str and len(row[6]) == 64
             and (row[7], row[8]) == (payload_sha, mark),
             "exact durable reservation differs before child")


def execute_fixed_diagnostic(name, args, ids):
    """Trusted registry callback. The command field is compared, never interpreted."""
    need(name == "terminal" and type(args) is dict and args == {"command": COMMAND},
         "only fixed reviewed diagnostic allowed")
    _identity_and_source()
    runtime.protected_terminal_entry(
        COMMAND, task_id=ids.task_id, session_id=ids.session_id,
        background=False, timeout=None, force=False, workdir=None, pty=False,
        notify_on_complete=False, watch_patterns=None, host_local=False,
        completion_output_chars=0, heartbeat=0, persist_on_release=False)
    runtime.protected_execution_plan(
        COMMAND, task_id=ids.task_id, session_id=ids.session_id,
        auto_background=None, promoted_from_foreground=None, background=False)
    runtime.protected_foreground_entry(
        COMMAND, task_id=ids.task_id, session_id=ids.session_id, metered=True)
    _reserved_fence(COMMAND, ids)
    print("RESERVATION_AND_NATIVE_CLAIM_REVALIDATED=PASS", flush=True)
    result = subprocess.run(
        ARGV, shell=False, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd="/", env={"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"},
        close_fds=True, timeout=5, check=False)
    need(result.returncode == 0 and result.stderr == b""
         and result.stdout == (OUTPUT + "\n").encode("ascii"),
         "fixed child result differs")
    print("FIXED_DIAGNOSTIC_CHILD_EXIT=0", flush=True)
    return json.dumps({"output": OUTPUT, "exit_code": 0, "error": None},
                      sort_keys=True, separators=(",", ":"))
