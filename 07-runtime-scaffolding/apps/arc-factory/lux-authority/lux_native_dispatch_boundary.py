"""Review-only adapter for the observed central model_tools dispatch boundary.

The trusted runtime must invoke check_entry BEFORE alias/bridge/middleware
handling, and dispatch_once instead of the actual registry invocation at the
final dispatch closure. It must bind task/turn identities from the claimed
native runtime, not model input, and prevent every alternate path. No monkey
patch, process privilege change, gateway install, native session mutation,
actual tool implementation, network, shell, or wake is included here.
"""
from dataclasses import dataclass

from lux_native_capture_gate import NativeTurn, check_terminal_request, reserve_terminal, capture_terminal
from lux_native_examiner import need


def _identifier(value):
    return type(value) is str and 0 < len(value) <= 256


@dataclass(frozen=True)
class DispatchScope:
    """Trusted native claim-to-dispatch context; identity propagation unqualified."""
    turn: NativeTurn
    task_id: str
    turn_id: str

    def __post_init__(self):
        need(isinstance(self.turn, NativeTurn) and _identifier(self.task_id)
             and _identifier(self.turn_id), "protected native dispatch scope required")


@dataclass(frozen=True)
class DispatchIds:
    """Observed native dispatcher ids; never tool argument fields."""
    task_id: str
    turn_id: str
    session_id: str
    tool_call_id: str


def check_entry(slot, scope, ids, *, tool_name, args):
    """Refuse before aliases, bridge tools, connectors or middleware run."""
    need(isinstance(scope, DispatchScope) and isinstance(ids, DispatchIds)
         and all(_identifier(v) for v in (
             ids.task_id, ids.turn_id, ids.session_id, ids.tool_call_id))
         and (ids.task_id, ids.turn_id, ids.session_id)
         == (scope.task_id, scope.turn_id, scope.turn.session),
         "native dispatch identity differs")
    check_terminal_request(slot, scope.turn, tool_name=tool_name, args=args,
                           call_id=ids.tool_call_id)


def dispatch_once(db, slot, scope, ids, *, tool_name, original_args, effective_args, invoke_registry):
    """Guard the exact final registry invocation and capture its untouched result.

    Check original and post-middleware arguments independently; do not invoke a
    connector, bridge or arbitrary callback selected by a model. The adapter's
    invoke_registry must be the fixed trusted native registry call. Passing a
    fake callable cannot qualify a live cycle. The protected runtime must still
    prevent direct registry calls and internal terminal process retries.
    """
    check_entry(slot, scope, ids, tool_name=tool_name, args=original_args)
    check_entry(slot, scope, ids, tool_name=tool_name, args=effective_args)
    need(callable(invoke_registry), "native registry callback required")
    # Use a fresh exact argument map. The model/middleware's mutable mappings
    # are not passed on after review. The callback is restricted to fixed tool.
    exact_args = {"command": effective_args["command"]}
    ticket = reserve_terminal(db, slot, scope.turn, tool_name="terminal",
                              args=exact_args, call_id=ids.tool_call_id)
    # A failure or exception after reservation leaves the slot unavailable.
    raw = invoke_registry("terminal", exact_args)
    capture_terminal(db, slot, ticket, raw)
    return raw
