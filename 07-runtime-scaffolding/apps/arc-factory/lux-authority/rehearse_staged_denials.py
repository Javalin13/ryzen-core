"""Re-run the exact source renderer and exercise only guarded function entries.

No Hermes modules are imported. Selected function definitions from the exact
staged source are compiled with deferred annotations and restricted globals.
Synthetic callers have NO runtime configuration/claim. Each must raise the
capture refusal before any native import, operation or tool implementation.
This is a negative hook-placement rehearsal, not full runtime execution,
sandbox certification, tool proof, gateway launch or wake authorization.
"""
import argparse
import ast
import asyncio
import __future__
import hashlib
from pathlib import Path
from types import SimpleNamespace
import os

import lux_native_protected_runtime as runtime
from lux_native_examiner import EvidenceRefused, need
from stage_hermes_native_capture import SOURCE_PINS, PATCHES, render


def checked_stage(root, destination, *, pins=SOURCE_PINS, patches=PATCHES):
    need(set(pins) == set(patches), "complete staged source pin set required")
    root, destination = Path(root), Path(destination)
    verified = {}
    for relative, expected in pins.items():
        original, candidate = root / relative, destination / relative
        need(original.is_file() and not original.is_symlink() and candidate.is_file()
             and not candidate.is_symlink(), "ordinary pinned stage source required")
        raw = original.read_bytes()
        need(hashlib.sha256(raw).hexdigest() == expected, "source pin differs: " + relative)
        generated = render(raw.decode("utf-8"), patches[relative], relative)
        need(candidate.read_bytes() == generated.encode("utf-8"), "stage candidate differs: " + relative)
        verified[relative] = generated
    return verified


def _fixture_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level != 0 or name != "lux_native_protected_runtime":
        raise RuntimeError("unexpected native import: " + name)
    return runtime


def load_entry(source, relative, name):
    tree = ast.parse(source, filename=relative)
    nodes = [node for node in ast.walk(tree)
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name]
    need(len(nodes) == 1, "unique staged entry required: " + name)
    node = nodes[0]
    # No decorators, top-level module state or native import execution.
    node.decorator_list = []
    code = compile(ast.Module(body=[node], type_ignores=[]), relative, "exec",
                   flags=__future__.annotations.compiler_flag, dont_inherit=True)
    env = {"__builtins__": {"__import__": _fixture_import, "getattr": getattr},
           "__name__": "lux_staged_denial_fixture"}
    exec(code, env)
    return env[name]


def rehearse(verified):
    need(runtime._configuration is None and runtime._claim.get() is None
         and runtime._budget.get() is None, "fresh unconfigured denial fixture required")
    agent = SimpleNamespace(session_id="fixture-session", _current_turn_id="fixture-turn")
    ref = SimpleNamespace(name="delegate_task", args={}, task_id="fixture-task",
                          call_id="fixture-call", trace=[])
    specs = (
        ("gateway/run_turn.py", "_run_agent_inner", (None, "fixture", "", [], None, "fixture-session"), {}),
        ("gateway/run_turn.py", "_run_agent_queued_followup", (None, None, None, None, None, None, None, None), {}),
        ("gateway/run_turn_runner.py", "_run_conversation_with_approval",
         (SimpleNamespace(_ctx=SimpleNamespace(session_id="fixture-session")), agent, [], None, None, None), {}),
        ("agent/tool_executor.py", "_execute_tool_calls_sequential",
         (agent, SimpleNamespace(tool_calls=[ref]), [], "fixture-task"), {}),
        ("agent/tool_executor.py", "submit_all", (None, None, []), {}),
        ("agent/tool_executor.py", "_dispatch_worker", (None, 0, ref, None, None), {}),
        ("agent/tool_executor.py", "_dispatch_authorized_once", (agent, None, ref),
         dict(execute=None, scope_block=None, display_index=None, begin_execution=None, authorization_gate=None)),
        ("agent/tool_executor.py", "_run_sequential_tool_execution_middleware", (agent,),
         dict(function_name="terminal", function_args={"command":"fixture"},
              effective_task_id="fixture-task", tool_call_id="fixture-call", execute=None)),
        ("gateway/session_ingress.py", "execute_admission", (None, ref, {}), {}),
        ("gateway/session_authority.py", "_stamp_claim", (None, None, None, {"fixture": True}), {}),
        ("agent/agent_runtime_helpers.py", "invoke_tool",
         (agent, "delegate_task", {}, "fixture-task", "fixture-call"), {}),
        ("agent/tool_executor.py", "_resolve_sequential_dispatch", (agent, ref, []), {}),
        ("model_tools.py", "handle_function_call", ("terminal", {"command": "fixture"}), {}),
        ("tools/terminal_tool.py", "terminal_tool", ("fixture",), {}),
        ("tools/terminal_tool.py", "_run_foreground", ("fixture", None, None),
         dict(task_id="fixture-task", session_id="fixture-session", session_key="fixture",
              cwd_key="fixture", workdir=None, approval_note=None, clear_interrupt=False)),
    )
    qualified = []
    for relative, name, args, kwargs in specs:
        fn = load_entry(verified[relative], relative, name)
        try:
            result = fn(*args, **kwargs)
            if asyncio.iscoroutine(result):
                asyncio.run(result)
        except EvidenceRefused as exc:
            # Only the actual configuration or context rejection is accepted.
            need(str(exc) in ("protected qualification not configured",
                              "protected native claim context absent",
                              "protected registry terminal context differs"),
                 "wrong staged denial: " + str(exc))
            qualified.append(relative + ":" + name)
        else:
            raise EvidenceRefused("staged entry unexpectedly executed: " + name)
    return qualified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--stage", type=Path, required=True)
    args = parser.parse_args()
    need(os.geteuid() != 0, "rehearse as unprivileged source owner")
    for item in rehearse(checked_stage(args.root, args.stage)):
        print("STAGED_ENTRY_NO_CONTEXT_DENIED=" + item)
    print("STAGED_NEGATIVE_ENTRY_REHEARSAL=PASS")
    print("LIVE_DEPLOYED=NO")
    print("RUNTIME_QUALIFIED=NO")


if __name__ == "__main__":
    main()
