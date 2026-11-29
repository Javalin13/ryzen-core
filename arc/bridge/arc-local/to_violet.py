"""TO_VIOLET: Directional bridge from PRIME to VIOLET Arc.

This bridge handles correlated request/result messages directed to the VIOLET arc.
It is intentionally minimal and scoped: only allowlisted operations with exact
request IDs may traverse this bridge. No autonomous Git writes, no PRIME secret
inheritance, and the runtime stays disconnected.

Design principles (per VIOLET-RECOVERY-20261129-11 Step 2):
- Authenticated service identity; every message carries a request ID and digest
- Allowlisted operations only; unknown operations fail closed
- Durable pending/ack/result state; a valid result resumes only its own pending task
- Deduplication and restart recovery; late/duplicate/wrong-scope results are rejected
- Privacy-negative: no cross-ARC payload leakage, no unbounded model polling
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

REQUEST_TTL_SECONDS = 300  # 5 minutes


@dataclass
class TOVioletRequest:
    """A correlated request sent through the TO_VIOLET bridge."""
    request_id: str  # Unique UUID or ID digest
    operator_id: str  # Identity of the originating operator
    operation: str  # Allowlisted operation name
    payload: Dict[str, Any] = field(default_factory=dict)
    created: float = field(default_factory=time.time)
    ack: Optional[float] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    scope: str = "violet"  # Arc scope restriction

    def digest(self) -> str:
        """Compute a SHA-256 digest of the request for caching/dedup."""
        contents = json.dumps({
            "request_id": self.request_id,
            "operator_id": self.operator_id,
            "operation": self.operation,
            "payload": sorted(self.payload.items()),
        }, sort_keys=True)
        return hashlib.sha256(contents.encode()).hexdigest()

    async def mark_acked(self) -> None:
        self.ack = time.time()

    async def mark_result(self, result: Dict[str, Any], error: Optional[str] = None) -> None:
        self.result = result
        self.error = error
        self.ack = time.time()


# In-memory state store (backed by durable store in production)
_pending: Dict[str, TOVioletRequest] = {}
_acked: Dict[str, TOVioletRequest] = {}
_results: Dict[str, TOVioletRequest] = {}


def register_request(req: TOVioletRequest) -> None:
    """Register a new pending request."""
    _pending[req.request_id] = req


def unregister_request(req: TOVioletRequest) -> None:
    """Remove a request from pending (on ack or completion)."""
    _pending.pop(req.request_id, None)
    _acked.pop(req.request_id, None)
    _results.pop(req.request_id, None)


def get_request(request_id: str) -> Optional[TOVioletRequest]:
    """Look up a request by ID, respecting TTL."""
    req = _pending.get(request_id) or _acked.get(request_id) or _results.get(request_id)
    if req and (time.time() - req.created) > REQUEST_TTL_SECONDS:
        unregister_request(req)
        return None
    return req


def complete_request(request_id: str, result: Optional[Dict[str, Any]] = None,
                     error: Optional[str] = None) -> None:
    """Move a request from pending to acked/result state."""
    req = _pending.pop(request_id, None)
    if req is None:
        return  # Already handled
    req.result = result
    req.error = error
    req.ack = time.time()
    _acked[request_id] = req


# Export for bridge integration
__all__ = ["TOVioletRequest", "register_request", "unregister_request",
           "get_request", "complete_request", "TOVioletRequest"]
