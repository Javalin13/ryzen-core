"""Stage nine exact pinned Hermes source copies for syntax review only.

Never imports or runs Hermes; never modifies source, service, config, state,
keys or policy. The generated partial qualification runtime is NOT deployable:
trusted bootstrap, real context propagation and earlier agent-loop tool
boundaries still need review and independent protection.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path

from lux_native_examiner import need, EvidenceRefused


SOURCE_PINS = {
    "gateway/run_turn.py": "aab16b3e3930d7a694a8af3b6ffc3bfb5fe176b809d38a8ed956d6026073d18a",
    "gateway/run_turn_runner.py": "3843440af2cd02c925e6adebd093090d35dbec5df79d8bb627d4f60960da2c97",
    "gateway/session_automation.py": "b5e8ea471d28b3b90fcfaceb60ec5f141bccfd7bb52554e5247c590c5b04cdf7",
    "gateway/session_authority.py": "5d1c249e909bb12dbec6cfeb00736dc20975e5810ffef888c13e0aaf2b8dfc47",
    "model_tools.py": "a62d2ac80ab2ec358bee75071228aee50e62c0dbd600a05a3cb5f2cf108ef267",
    "gateway/session_ingress.py": "060e9b3a65c876f1a3d4a10c3d2e4fea9251348611530bf60eebec1174ffa732",
    "agent/tool_executor.py": "7f0becdcc9a65b784add9fe12539119442d4bf2a681f2ebf8a744426c74f2964",
    "agent/agent_runtime_helpers.py": "9954b8c89a880842e97eaeacf53bd5683b0d2f321f3ac2846494f35160ba6605",
    "tools/terminal_tool.py": "eaefd9ea7abff927274c7664a9d6b93c96dd34d7f1b95b42a3748064ff120ce7",
}

# Exact unique anchors within named AST definitions, not global text rewrites.
PATCHES = {
    "gateway/run_turn.py": (
        ("_run_agent_inner",
         '        if self._get_proxy_url():',
         '        from lux_native_protected_runtime import protected_gateway_model_route, refuse_out_of_process_route\n'
         '        protected_gateway_model_route(session_id)\n'
         '        if self._get_proxy_url():\n'
         '            refuse_out_of_process_route()'),
        ("_run_agent_queued_followup",
         '        from gateway.run import _preserve_queued_followup_history_offset',
         '        from lux_native_protected_runtime import refuse_followup_turn\n'
         '        refuse_followup_turn()\n'
         '        from gateway.run import _preserve_queued_followup_history_offset'),
    ),
    "gateway/run_turn_runner.py": (
        ("_run_conversation_with_approval",
         '        from gateway.run import _wrap_current_message_with_observed_context',
         '        from lux_native_protected_runtime import protected_model_entry\n'
         '        protected_model_entry(self._ctx.session_id)\n'
         '        from gateway.run import _wrap_current_message_with_observed_context'),
    ),
    "gateway/session_automation.py": (
        ("admit_automation",
         "        replaced[:] = [replaces] if created and replaces is not None else []",
         "        from lux_native_protected_runtime import capture_queue\n"
         "        capture_queue(admission_row(row), created=created)\n"
         "        replaced[:] = [replaces] if created and replaces is not None else []"),
    ),
    "gateway/session_authority.py": (
        ("_stamp_claim",
         "        if row:  # None or False (the head changed under the write) claimed nothing\n"
         "            with live.event_stream.lock:",
         "        if row:  # None or False (the head changed under the write) claimed nothing\n"
         "            from lux_native_protected_runtime import capture_claim\n"
         "            capture_claim(row)\n"
         "            with live.event_stream.lock:"),
        ("_drain",
         "                with admission_turn_scope(self, ref, live, row):",
         "                from lux_native_protected_runtime import claimed_turn_scope\n"
         "                with admission_turn_scope(self, ref, live, row), claimed_turn_scope(row):"),
    ),
    "gateway/session_ingress.py": (
        ("execute_admission",
         "    busy_turn_started(row['admission_id'])",
         "    from lux_native_protected_runtime import protected_ingress_entry, refuse_out_of_process_route\n"
         "    protected_ingress_entry(ref, row)\n"
         "    busy_turn_started(row['admission_id'])"),
        ("execute_admission",
         "    if policy is not None and policy.source == 'cron':",
         "    if policy is not None and policy.source == 'cron':\n"
         "        refuse_out_of_process_route()"),
        ("execute_admission",
         "    if policy is not None:\n        return await admit_managed(authority, ref, row, policy)",
         "    if policy is not None:\n        refuse_out_of_process_route()"),
    ),
    "agent/tool_executor.py": (
        ("_execute_tool_calls_sequential",
         '    _tool_budget = _budget_for_agent(agent)  # once per turn, not per result',
         '    from lux_native_protected_runtime import protected_single_batch\n'
         '    protected_single_batch(assistant_message.tool_calls)\n'
         '    _tool_budget = _budget_for_agent(agent)  # once per turn, not per result'),
        ("submit_all",
         '        futures = []',
         '        from lux_native_protected_runtime import refuse_concurrent_tool_batch\n'
         '        refuse_concurrent_tool_batch()\n'
         '        futures = []'),
        ("_dispatch_worker",
         '        agent = self.agent',
         '        from lux_native_protected_runtime import refuse_concurrent_tool_batch\n'
         '        refuse_concurrent_tool_batch()\n'
         '        agent = self.agent'),
        ("_dispatch_authorized_once",
         '    def _advance_start_order(callback=None) -> None:',
         '    from lux_native_protected_runtime import protected_entry\n'
         '    protected_entry(ref.name, ref.args, task_id=ref.task_id,\n'
         '        turn_id=getattr(agent, "_current_turn_id", "") or "",\n'
         '        session_id=agent.session_id or "", tool_call_id=ref.call_id)\n'
         '    def _advance_start_order(callback=None) -> None:'),
        ("_hermes_pipeline",
         '        request_result = apply_tool_request_middleware(',
         '        from lux_native_protected_runtime import protected_entry\n'
         '        protected_entry(function_name, function_args, task_id=effective_task_id,\n'
         '            turn_id=getattr(agent, "_current_turn_id", "") or "",\n'
         '            session_id=agent.session_id or "", tool_call_id=tool_call_id)\n'
         '        protected_entry(function_name, relay_args, task_id=effective_task_id,\n'
         '            turn_id=getattr(agent, "_current_turn_id", "") or "",\n'
         '            session_id=agent.session_id or "", tool_call_id=tool_call_id)\n'
         '        request_result = apply_tool_request_middleware('),
        ("_run_sequential_tool_execution_middleware",
         '    from agent.tool_dispatch_helpers import _extend_tool_timeout',
         '    from lux_native_protected_runtime import protected_entry\n'
         '    protected_entry(function_name, function_args, task_id=effective_task_id,\n'
         '        turn_id=getattr(agent, "_current_turn_id", "") or "",\n'
         '        session_id=agent.session_id or "", tool_call_id=tool_call_id)\n'
         '    from agent.tool_dispatch_helpers import _extend_tool_timeout'),
        ("_run_sequential_tool_execution_middleware",
         '    if prepared is not None:\n        authorization_gate = prepared.batch.authorization_gate',
         '    if prepared is not None:\n'
         '        from lux_native_protected_runtime import refuse_concurrent_tool_batch\n'
         '        refuse_concurrent_tool_batch()\n'
         '        authorization_gate = prepared.batch.authorization_gate'),
        ("_resolve_sequential_dispatch",
         '    if function_name != "delegate_task" and function_name in INLINE_TOOL_EXECUTORS:',
         "    from lux_native_protected_runtime import protected_entry, refuse_nonregistry_tool\n"
         "    protected_entry(function_name, function_args, task_id=effective_task_id,\n"
         '        turn_id=getattr(agent, "_current_turn_id", "") or "",\n'
         '        session_id=agent.session_id or "", tool_call_id=tool_call_id)\n'
         '    if function_name != "delegate_task" and function_name in INLINE_TOOL_EXECUTORS:\n'
         "        refuse_nonregistry_tool()"),
        ("_resolve_sequential_dispatch",
         '    if function_name == "delegate_task":',
         '    if function_name == "delegate_task":\n        refuse_nonregistry_tool()'),
        ("_resolve_sequential_dispatch",
         "    if is_context_engine_tool(agent, function_name):",
         "    if is_context_engine_tool(agent, function_name):\n        refuse_nonregistry_tool()"),
        ("_resolve_sequential_dispatch",
         "    if is_memory_provider_tool(agent, function_name):",
         "    if is_memory_provider_tool(agent, function_name):\n        refuse_nonregistry_tool()"),
    ),
    "agent/agent_runtime_helpers.py": (
        ("invoke_tool",
         "    from agent.inline_tool_executors import (",
         "    from lux_native_protected_runtime import protected_entry, refuse_nonregistry_tool\n"
         "    protected_entry(function_name, function_args, task_id=effective_task_id,\n"
         '        turn_id=getattr(agent, "_current_turn_id", "") or "",\n'
         '        session_id=agent.session_id or "", tool_call_id=tool_call_id)\n'
         "    from agent.inline_tool_executors import ("),
        ("invoke_tool",
         "    if inline_executor is not None:",
         "    if inline_executor is not None:\n        refuse_nonregistry_tool()"),
    ),
    "model_tools.py": (
        ("handle_function_call",
         "    function_args = coerce_tool_args(function_name, function_args)",
         "    from lux_native_protected_runtime import protected_entry\n"
         "    protected_entry(function_name, function_args, task_id=task_id, turn_id=turn_id,\n"
         "                    session_id=session_id, tool_call_id=tool_call_id)\n"
         "    function_args = coerce_tool_args(function_name, function_args)"),
        ("_execute_tool",
         "        from tools.connectors import dispatch_connector_call, is_connector_name\n"
         "        if is_connector_name(function_name):\n"
         "            return dispatch_connector_call(function_name, next_args, ids.tool_call_id, ids.turn_id, ids.task_id)\n"
         "        return registry.dispatch(function_name, next_args, **dispatch_kwargs)",
         "        from lux_native_protected_runtime import protected_registry_dispatch\n"
         "        return protected_registry_dispatch(function_name, original_args, next_args, ids,\n"
         "            lambda name, args: registry.dispatch(name, args, **dispatch_kwargs))"),
    ),
    "tools/terminal_tool.py": (
        ("terminal_tool",
         "    from hermes_cli.observability.shared_metrics_loop import record_terminal_backend as _metered",
         "    from lux_native_protected_runtime import protected_terminal_entry, protected_execution_plan\n"
         "    protected_terminal_entry(command, task_id=task_id, session_id=session_id,\n"
         "        background=background, timeout=timeout, force=force, workdir=workdir, pty=pty,\n"
         "        notify_on_complete=notify_on_complete, watch_patterns=watch_patterns, host_local=_host_local,\n"
         "        completion_output_chars=_completion_output_chars, heartbeat=heartbeat,\n"
         "        persist_on_release=persist_on_release)\n"
         "    from hermes_cli.observability.shared_metrics_loop import record_terminal_backend as _metered"),
        ("terminal_tool",
         '        auto_bg = getattr(plan, "auto_background_command", None)',
         '        auto_bg = getattr(plan, "auto_background_command", None)\n'
         "        protected_execution_plan(command, task_id=task_id, session_id=session_id,\n"
         '            auto_background=auto_bg, promoted_from_foreground=getattr(plan, "promoted_from_foreground_timeout", None),\n'
         "            background=background)"),
        ("_run_foreground",
         "    from hermes_cli.observability.shared_metrics_harness import record_terminal_outcome\n"
         "    max_retries = 3",
         "    from lux_native_protected_runtime import protected_foreground_entry\n"
         "    protected_foreground_entry(command, task_id=task_id, session_id=session_id, metered=metered)\n"
         "    from hermes_cli.observability.shared_metrics_harness import record_terminal_outcome\n"
         "    max_retries = 0"),
    ),
}


def render(source, changes, relative):
    for method, anchor, replacement in changes:
        tree = ast.parse(source, filename=relative)
        functions = [node for node in ast.walk(tree)
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == method]
        need(len(functions) == 1, "unique source function required: " + relative + ":" + method)
        node = functions[0]
        lines = source.splitlines(keepends=True)
        begin, end = node.lineno - 1, node.end_lineno
        original = "".join(lines[begin:end])
        need(original.count(anchor) == 1, "exact source anchor differs: " + relative + ":" + method)
        source = "".join(lines[:begin]) + original.replace(anchor, replacement, 1) + "".join(lines[end:])
    compile(source, relative, "exec", dont_inherit=True)
    return source


def stage(root, destination, *, pins=SOURCE_PINS, patches=PATCHES):
    root, dest = Path(root).resolve(strict=True), Path(destination).absolute()
    need(root.is_dir() and not dest.exists() and not dest.is_symlink()
         and root not in dest.parent.resolve().parents and dest.parent.resolve() != root,
         "stage requires a new directory outside the live source tree")
    need(set(pins) == set(patches), "complete source pins required")
    staged = {}
    manifest = {}
    for relative, expected in pins.items():
        rel = Path(relative)
        need(not rel.is_absolute() and ".." not in rel.parts, "invalid staged source path")
        path = root / rel
        need(path.is_file() and not path.is_symlink(), "ordinary pinned source required")
        try:
            raw = path.read_bytes()
        except OSError:
            need(False, "source unavailable: " + relative)
        need(hashlib.sha256(raw).hexdigest() == expected, "source pin differs: " + relative)
        patched = render(raw.decode("utf-8"), patches[relative], relative).encode("utf-8")
        staged[relative] = patched
        manifest[relative] = {"original_sha256": expected,
                              "staged_sha256": hashlib.sha256(patched).hexdigest()}
    # Verify all sources/anchors/syntax before creating any output.
    dest.mkdir(mode=0o700)
    for relative, raw in staged.items():
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with target.open("xb") as stream:
            stream.write(raw)
        target.chmod(0o600)
    with (dest / "manifest.json").open("x") as stream:
        json.dump({"protocol": "RYZ3N-NATIVE-STAGE/1", "files": manifest,
                   "live_deployed": False, "runtime_qualified": False}, stream, sort_keys=True)
    (dest / "manifest.json").chmod(0o600)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    try:
        need(os.geteuid() != 0, "stage as unprivileged source owner, never root")
        result = stage(args.root, args.destination)
    except (EvidenceRefused, SyntaxError, UnicodeError, OSError) as exc:
        parser.exit(1, "NATIVE_SOURCE_STAGE=REFUSED " + str(exc) + "\n")
    for name, hashes in result.items():
        print(f"STAGED={name} ORIGINAL={hashes['original_sha256']} CANDIDATE={hashes['staged_sha256']}")
    print("PINNED_SOURCE_STAGE=PASS")
    print("STAGED_SYNTAX=PASS")
    print("LIVE_DEPLOYED=NO")
    print("RUNTIME_QUALIFIED=NO")


if __name__ == "__main__":
    main()
