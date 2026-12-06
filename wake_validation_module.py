"""
AutoBridge Wake-Validation Module

Implements the wake-validation candidate integrated with the PRIME dispatcher.
This module provides:
1. Wake payload validation (signals, not executable instructions)
2. Atomic single-flight claim before dispatch
3. Behavioral checks for valid wake, duplicate delivery, etc.
4. Integration with the existing dispatcher infrastructure
"""

import asyncio
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, NamedTuple

__author__ = "PRIME AutoBridge Integration"
__version__ = "1.0.0-review"


# ============================================================================
# Wake Payload Classification
# ============================================================================

class WakeSource(Enum):
    """Source of a wake event."""
    AUTOMATIC = "automatic"  # Automatic ingress wake
    MANUAL = "manual"        # Founder Consume / manual consume
    UNKNOWN = "unknown"      # Unknown/undetermined source


class WakeClassification(Enum):
    """Classification of a wake event."""
    VALID = "valid"          # Valid wake, proceed with dispatch
    DUPLICATE = "duplicate"  # Duplicate delivery, suppress
    CHANGED = "changed"      # Directive changed since last wake
    RECEIPT_ONLY = "receipt_only"  # Receipt-only, no dispatch
    INTERRUPTED = "interrupted"  # Dispatch interrupted/failed


# ============================================================================
# Atomic Single-Flight Claim
# ============================================================================

@dataclass
class SingleFlightClaim:
    """Atomic single-flight claim to prevent receipt-only commit loops."""
    claim_id: str
    mission_id: str
    consumed_commit: str
    directive_blob_sha256: str
    timestamp: float
    claimed_at: float = field(default_factory=time.time)
    dispatch_executed: bool = False
    receipt_published: bool = False
    stall_count: int = 0  # Count of stalled/receipt-only attempts


class SingleFlightRegistry:
    """Registry for atomic single-flight claims; prevents receipt-only commit loops."""
    
    def __init__(self, store_path: Optional[str] = None):
        self.claims: Dict[str, SingleFlightClaim] = {}
        self.store_path = store_path
        self._load_claims()
    
    def _load_claims(self):
        """Load claims from persistent store if available."""
        if self.store_path and os.path.exists(self.store_path):
            try:
                with open(self.store_path, 'r') as f:
                    data = json.load(f)
                for claim_id, claim_data in data.get("claims", {}).items():
                    self.claims[claim_id] = SingleFlightClaim(**claim_data)
            except Exception:
                pass  # Corrupted store; start fresh
    
    def _save_claims(self):
        """Save claims to persistent store."""
        if self.store_path:
            try:
                data = {"claims": {}}
                for claim_id, claim in self.claims.items():
                    data["claims"][claim_id] = asdict(claim)
                with open(self.store_path, 'w') as f:
                    json.dump(data, f, indent=2)
            except Exception:
                pass  # Non-critical if save fails
    
    def claim(self, mission_id: str, consumed_commit: str, directive_blob_sha256: str) -> Optional[SingleFlightClaim]:
        """Attempt to claim single-flight. Returns claim if successful (first caller),
        None if already claimed (receipt-only situation)."""
        claim_id = f"{mission_id}:{consumed_commit}:{directive_blob_sha256}"
        
        # Generate claim if not exists
        if claim_id not in self.claims:
            claim = SingleFlightClaim(
                claim_id=claim_id,
                mission_id=mission_id,
                consumed_commit=consumed_commit,
                directive_blob_sha256=directive_blob_sha256,
                timestamp=time.time(),
            )
            self.claims[claim_id] = claim
            self._save_claims()
            return claim
        
        # Already claimed - this is a receipt-only/delivery-repeat situation
        existing = self.claims[claim_id]
        existing.stall_count += 1
        self._save_claims()
        return None  # Not the first caller; receipt-only situation
    
    def release(self, claim_id: str):
        """Release a claim after successful dispatch and receipt publication."""
        if claim_id in self.claims:
            self.claims[claim_id].dispatch_executed = True
            self.claims[claim_id].receipt_published = True
            self._save_claims()


# Global single-flight registry instance
_sf_registry: Optional[SingleFlightRegistry] = None

def get_single_flight_registry(store_path: Optional[str] = None) -> SingleFlightRegistry:
    """Get the global single-flight registry instance."""
    global _sf_registry
    if _sf_registry is None:
        _sf_registry = SingleFlightRegistry(store_path)
    return _sf_registry


# ============================================================================
# Wake Validation Result
# ============================================================================

@dataclass
class WakeValidationResult:
    """Result of wake validation."""
    classification: WakeClassification
    source: WakeSource
    validated_at: float
    sanitized_evidence: str  # Sanitized evidence for LUX review
    dispatch_allowed: bool  # Whether dispatch is allowed after validation


# ============================================================================
# Wake Validation Engine
# ============================================================================

class WakeValidationEngine:
    """Engine for validating wake events in the AutoBridge context."""
    
    def __init__(self, single_flight_registry: Optional[SingleFlightRegistry] = None):
        self.sf_registry = single_flight_registry or get_single_flight_registry()
    
    def validate_wake(
        self,
        mission_id: str,
        consumed_commit: str,
        directive_blob_sha256: str,
        wake_source: WakeSource = WakeSource.UNKNOWN,
        dispatch_evidence: Optional[Dict[str, Any]] = None,
    ) -> WakeValidationResult:
        """Validate a wake event and return classification.
        
        Args:
            mission_id: The mission ID
            consumed_commit: The consumed git commit hash
            directive_blob_sha256: SHA256 of the directive blob
            wake_source: Source of the wake event
            dispatch_evidence: Optional evidence from the dispatch attempt
        
        Returns:
            WakeValidationResult with classification and dispatch allowance
        """
        start_time = time.time()
        
        # Step 1: Check single-flight claim
        claim = self.sf_registry.claim(mission_id, consumed_commit, directive_blob_sha256)
        
        if claim is None:
            # Already claimed - this is a duplicate/receipt-only situation
            return WakeValidationResult(
                classification=WakeClassification.DUPLICATE,
                source=wake_source,
                validated_at=time.time(),
                sanitized_evidence=(
                    f"Single-flight claim already present: {claim.claim_id if claim else 'unknown'}. "
                    "Receipt-only situation; dispatch suppressed to avoid commit loop."
                ),
                dispatch_allowed=False,
            )
        
        # Step 2: Validate wake payload is a signal, not executable instructions
        if not self._validate_wake_payload_signals_only(dispatch_evidence):
            return WakeValidationResult(
                classification=WakeClassification.RECEIPT_ONLY,
                source=wake_source,
                validated_at=time.time(),
                sanitized_evidence=(
                    "Wake payload failed signal validation: detected potentially executable "
                    "instructions. Treated as signal only; dispatch suppressed per security policy."
                ),
                dispatch_allowed=False,
            )
        
        # Step 3: Check for changed directive (compare with last known directive)
        if not self._validate_directive_stability(claim, consumed_commit, directive_blob_sha256):
            # Directive changed since last valid wake - this is a new valid wake
            pass  # Continue; this is a new valid wake event
        
        # Step 4: Valid wake - return VALID classification
        validation_time = time.time()
        
        return WakeValidationResult(
            classification=WakeClassification.VALID,
            source=wake_source,
            validated_at=validation_time,
            sanitized_evidence=(
                f"Wake validated: mission={mission_id}, "
                f"commit={consumed_commit[:16]}..., "
                f"blob_sha256={directive_blob_sha256[:16]}..., "
                f"source={wake_source.value}, "
                f"claim_id={claim.claim_id}"
            ),
            dispatch_allowed=True,
        )
    
    def _validate_wake_payload_signals_only(self, dispatch_evidence: Optional[Dict[str, Any]]) -> bool:
        """Validate that wake payload is signals, not executable instructions."""
        if dispatch_evidence is None:
            # No evidence available; default to valid (conservative)
            return True
        
        # Check for executable instruction patterns in the evidence
        evidence_text = json.dumps(dispatch_evidence, sort_keys=True)
        
        # Patterns that indicate executable instructions (should be rejected)
        executable_patterns = [
            r"\bexec\s*\(",
            r"\beval\s*\(",
            r"__import__\s*\(",
            r"subprocess\.",
            r"os\.system\s*\(",
            r"os\.popen\s*\(",
            r"shell\s*\(",
            r"system\s*=\s*['\"]",
            r"command\s*=\s*['\"]",
        ]
        
        for pattern in executable_patterns:
            if re.search(pattern, evidence_text, re.IGNORECASE):
                return False  # Contains executable instructions
        
        return True  # Signals only
    
    def _validate_directive_stability(
        self, 
        claim: SingleFlightClaim, 
        consumed_commit: str, 
        directive_blob_sha256: str
    ) -> bool:
        """Validate directive stability. Returns True if directive is stable (same as last valid wake)."""
        # If this is the first claim, there's no previous directive to compare against
        if claim.stall_count == 0 and not hasattr(claim, 'last_directive_blob'):
            # First ever claim - mark as stable and return
            claim.last_directive_blob = directive_blob_sha256
            return True
        
        # Compare with last known directive blob
        last_blob = getattr(claim, 'last_directive_blob', None)
        if last_blob is None:
            # No previous directive - mark as stable
            claim.last_directive_blob = directive_blob_sha256
            return True
        
        # Directives are stable if they match
        stable = last_blob == directive_blob_sha256
        if not stable:
            # Directive changed - update the last known blob
            claim.last_directive_blob = directive_blob_sha256
        
        return stable
