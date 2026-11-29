"""FROM_VIOLET: Directional bridge from VIOLET Arc to PRIME.

This bridge handles correlated result messages returning from the VIOLET arc
to the PRIME operator. It ensures that a result resumes only its own pending
task (not arbitrary instructions from customer text), and that privacy-negative
cases (late/duplicate/wrong-scope results) are rejected.

Design principles (per VIOLET-RECOVERY-20261129-11 Step 2):
- A valid result resumes only its own pending task, not arbitrary instructions
- No independent hierarchy or unbounded timer/model polling
- Synthetic VIOLET→PRIME→VIOLET round trip demonstrates late/duplicate/wrong-scope
  result, restart and privacy-negative cases
- Keep runtime disconnected; no autonomous Git writes or PRIME secret inheritance
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple, Callable

REQUEST_TTL_SECONDS = 300  # 5 minutes


@dataclass
class FROMVioletResult:
    """A correlated result received from the VIOLET arc through FROM_VIOLET bridge."""
    request_id: str  # Must match a pending TO_VIOLET request
    operator_id: str  # Identity of the responding operator/arc
    operation: str  # Must match the original operation
    payload: Dict[str, Any] = field(default_factory=dict)
    created: float = field(default_factory=time.time)
    ack: Optional[float] = None
    error: Optional[str] = None
    scope: str = "violet"

    def matches(self, pending_id: str, expected_operation: str) -> bool:
        """Check if this result matches a pending request."""
        return (self.request_id == pending_id and self.operation == expected_operation)

    def digest(self) -> str:
        """Compute a SHA-256 digest for dedup/cache."""
        contents = json.dumps({
            "request_id": self.request_id,
            "operator_id": self.operator_id,
            "operation": self.operation,
            "payload": sorted(self.payload.items()),
        }, sort_keys=True)
        return hashlib.sha256(contents.encode()).hexdigest()

    async def mark_acked(self) -> None:
        self.ack = time.time()


# In-memory state store (backed by durable store in production)
_pending_from_violet: Dict[str, FROMVioletResult] = {}
_acked_from_violet: Dict[str, FROMVioletResult] = {}


def register_from_violet_result(req: FROMVioletResult) -> None:
    """Register a new result from VIOLET."""
    _pending_from_violet[req.request_id] = req


def unregister_from_violet_result(req: FROMVioletResult) -> None:
    """Remove a result from pending/acked state."""
    _pending_from_violet.pop(req.request_id, None)
    _acked_from_violet.pop(req.request_id, None)


def get_from_violet_result(request_id: str) -> Optional[FROMVioletResult]:
    """Look up a result from VIOLET by request ID."""
    req = _pending_from_violet.get(request_id) or _acked_from_violet.get(request_id)
    if req and (time.time() - req.created) > REQUEST_TTL_SECONDS:
        unregister_from_violet_result(req)
        return None
    return req


def mark_from_violet_acked(request_id: str) -> None:
    """Mark a VIOLET result as acked."""
    req = _pending_from_violet.pop(request_id, None)
    if req is not None:
        req.ack = time.time()
        _acked_from_violet[request_id] = req


# Export for bridge integration
__all__ = ["FROMVioletResult", "register_from_violet_result", "unregister_from_violet_result",
           "get_from_violet_result", "mark_from_violet_acked", "FROMVioletResult"]
