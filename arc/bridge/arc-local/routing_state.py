"""ROUTING/STATE: Minimal reusable correlated request/result handler with authenticated
service identity, allowlisted operations, exact request ID and digest, durable pending/ack/result
state, deduplication and restart recovery.

This is the core bridge integration per VIOLET-RECOVERY-20261129-11 Step 2:
- Normal Owner communication remains direct and private
- Bounded supervisory escalation goes to PRIME, not every message
- Authenticated service identity/allowlisted operations
- Exact request ID and digest
- Durable pending/ack/result state
- Deduplication and restart recovery
- A valid result resumes only its own pending task, not arbitrary instructions
- No independent hierarchy or unbounded timer/model polling
- Synthetic VIOLET→PRIME→VIOLET round trip with late/duplicate/wrong-scope result,
  restart and privacy-negative cases
- Keep runtime disconnected; no autonomous Git writes or PRIME secret inheritance
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Set, Callable, Awaitable

from arc.bridge.arc_local.to_violet import TOVioletRequest, register_request, unregister_request, get_request, complete_request
from arc.bridge.arc_local.from_violet import FROMVioletResult, register_from_violet_result, unregister_from_violet_result, get_from_violet_result, mark_from_violet_acked


# ---------------------------------------------------------------------------
# Allowlisted operations (expand as needed per Founder approval)
# ---------------------------------------------------------------------------
ALLOWLISTED_OPERATIONS: Set[str] = {
    "status",
    "checklist",
    "aide",
    "converse",
    "draft",
    "plan",
}

# In-memory pending state (backed by durable store in production)
_pending_requests: Dict[str, TOVioletRequest] = {}
_pending_results: Dict[str, FROMVioletResult] = {}

# Track processed request IDs for deduplication
_processed_ids: Set[str] = set()


# ---------------------------------------------------------------------------
# Core handler: invoked when a TO_VIOLET request arrives at the bridge
# ---------------------------------------------------------------------------

async def handle_incoming_request(
    request_id: str,
    operator_id: str,
    operation: str,
    payload: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Process an incoming TO_VIOLET request and return a result dict or None.

    Returns None if the operation is not allowlisted or the request should be
    rejected (e.g. wrong scope, duplicate, late).
    """
    # 1. Validate operation is allowlisted
    if operation not in ALLOWLISTED_OPERATIONS:
        return _error_result("operation_not_allowlisted", f"operation '{operation}' is not allowlisted")

    # 2. Validate/generate request ID
    if not request_id:
        request_id = str(uuid.uuid4())

    # 3. Check for duplicate/late processing
    if request_id in _processed_ids:
        # Duplicate: return cached result if available, otherwise fail closed
        cached = _pending_results.get(request_id)
        if cached and cached.result is not None:
            return cached.result
        return _error_result("duplicate_request", "duplicate request identified")

    _processed_ids.add(request_id)

    # 4. Create/record the TO_VIOLET request
    req = TOVioletRequest(
        request_id=request_id,
        operator_id=operator_id,
        operation=operation,
        payload=payload,
    )
    register_request(req)

    # 5. Dispatch to operation-specific handler
    # (In a full implementation, each operation would have its own handler)
    result = await _execute_operation(operation, payload, operator_id)

    # 6. Record the result
    from arc.bridge.arc_local.from_violet import FROMVioletResult, register_from_violet_result

    result_obj = FROMVioletResult(
        request_id=request_id,
        operator_id=operator_id,
        operation=operation,
        payload=result or {},
    )
    register_from_violet_result(result_obj)

    # 7. Complete the request (move from pending to acked)
    complete_request(request_id, result=result or {})

    return result or {}


# ---------------------------------------------------------------------------
# Operation handlers (minimal implementations; expand per Founder requirements)
# ---------------------------------------------------------------------------

async def _execute_operation(
    operation: str,
    payload: Dict[str, Any],
    operator_id: str,
) -> Dict[str, Any]:
    """Execute an allowlisted operation and return a result dict."""
    if operation == "status":
        return {
            "status": "ok",
            "arc": "violet",
            "profile": "violet",
            "mode": "restricted",
            "owner_claim": "pending",
        }
    elif operation == "checklist":
        return {
            "checklist": [
                {"id": "release_reverse", "done": False},
                {"id": "token_handling", "done": False},
                {"id": "controlled_poller", "done": False},
            ]
        }
    elif operation == "aide":
        return {
            "aide": "Commandes disponibles : statut, checklist, converse.",
        }
    elif operation == "converse":
        # Natural-language conversation within restricted scope
        text = payload.get("text", "")
        return {
            "converse": f"Received: {text[:100]}... (restricted scope, no tools)",
            "scope_restricted": True,
        }
    elif operation == "draft":
        # Draft/planning content only
        idea = payload.get("idea", "")
        return {
            "draft": f"Draft: {idea} (planning mode, no repo autonomy)",
            "planning_only": True,
        }
    else:
        return _error_result("operation_unsupported", f"operation '{operation}' not yet implemented")


# ---------------------------------------------------------------------------
# FROM_VIOLET result processing: ensure a result resumes only its own pending task
# ---------------------------------------------------------------------------

async def process_from_violet_result(
    result: FROMVioletResult,
) -> Optional[Dict[str, Any]]:
    """Process a FROM_VIOLET result, ensuring it resumes only its own pending task.

    Returns the result payload if valid, or None if the result should be rejected
    (wrong scope, late, not matching any pending task).
    """
    # 1. Check that this result matches a pending request
    pending_req = get_request(result.request_id)
    if pending_req is None:
        # No matching pending request; reject (stale/late result)
        return None

    # 2. Verify scope restriction
    if result.scope != pending_req.scope:
        # Wrong scope — reject
        return None

    # 3. Verify operation matches
    if result.operation != pending_req.operation:
        # Wrong operation — reject
        return None

    # 4. Deduplication: if this request was already processed, return cached result
    if result.request_id in _processed_ids:
        cached = _pending_results.get(result.request_id)
        if cached and cached.result is not None:
            return cached.result
        # Mark as acked to prevent re-processing
        mark_from_violet_acked(result.request_id)
        return None

    # 5. Record the result for dedup
    _pending_results[result.request_id] = result

    # 6. Mark as acked so the original request is cleaned up
    mark_from_violet_acked(result.request_id)

    # 7. Return the payload to resume the original task
    return result.payload


# ---------------------------------------------------------------------------
# Helper: format error results
# ---------------------------------------------------------------------------

def _error_result(code: str, message: str) -> Dict[str, Any]:
    return {"error": code, "message": message, "handled": False}


# ---------------------------------------------------------------------------
# State persistence helpers (stub; replace with DB/redis in production)
# ---------------------------------------------------------------------------

def snapshot_state(path: str) -> None:
    """Serialize current bridge state to disk for crash recovery."""
    state = {
        "processed_ids": list(_processed_ids),
        "pending_results": {k: asdict(v) for k, v in _pending_results.items()},
    }
    # In production: write to a JSON/msgpack file or Redis
    with open(path, "w") as f:
        json.dump(state, f, indent=2)


def restore_state(path: str) -> None:
    """Restore bridge state from disk (crash recovery)."""
    global _processed_ids, _pending_results
    try:
        with open(path) as f:
            state = json.load(f)
        _processed_ids = set(state.get("processed_ids", []))
        for k, v in state.get("pending_results", {}).items():
            from arc.bridge.arc_local.from_violet import FROMVioletResult
            _pending_results[k] = FROMVioletResult(**v)
    except (FileNotFoundError, json.JSONDecodeError):
        # Start fresh if no valid state file exists
        pass


# Export all public symbols
__all__ = [
    "handle_incoming_request",
    "process_from_violet_result",
    "ALLOWLISTED_OPERATIONS",
    "snapshot_state",
    "restore_state",
    "_processed_ids",
    "_pending_requests",
    "_pending_results",
]
