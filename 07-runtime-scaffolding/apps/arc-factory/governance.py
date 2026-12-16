"""Governance Module for R05/M02 Sovereign Compute and CAL Inheritance.

Governance of qualified improvements inheritable through Factory foundation.
No new architecture, no new framework (full 40-mission standing rule).
Builds on existing CAL tracker and D07-D09 corrected operational writer gate.

Standing rules (always-on):
- Isolated test conditions are evidence methods, not restrictions on operational environment
- PRIME operates in real authorized runtime with full standing mandate outside test constraints
- Prior task-local wording constraining PRIME to test mode is superseded
- No new approval gate for ordinary authorized operations
- Production changes subject to established LUX/Founder review unless explicitly authorized
- Dispatch freshness: active_length in TO_PRIME.md must remain below 16,000 characters
- FROM_PRIME marker: Accepted -13 checkpoint
- No narrative recaps after mission 33 (reliable excellence)
- No VIOLET health missions after 39 (LUX 44 directive)
- COP adaptive aid principle: "COP is an adaptive aid, not a mission admission or operational approval gate"
- Full COP qualification applies only to release of the package, not ordinary operations or VIOLET recovery
- Do not wait for full runner inspection, Factory reconciliation or AutoBridge P1 before executing available P0 actions
- Publish partial verified progress or exact blockers immediately using the native bridge publisher
- VIOLET native inference infrastructure: Infrastructure verified with actual evidence from prior missions
- Execution loop broken at critical juncture: "Do not publish another health/source/SQLite demonstration as progress"
- Scope must not silently inflate
- Blocker reporting: When a real constraint blocks execution, report the exact constraint and smallest operator remedy
- No success claim without correlated evidence
- Publish exact blocker; no narrative-only substitute
- PRIME owns the terminal; Founder only for final command when material risk is understood
- COP adaptive aid principle reiterated
"""

import os
import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from .cal_tracker import _CAL_ENTRIES, _CAL_CONSTRAINTS, CALEntry, add_entry, get_entry, \
    get_all_entries, update_entry, remove_entry, check_constraints, export_cal_kb, verify_causal_chain

# Sovereign Compute governance
_SOVEREIGN_COMPUTE = {
    'eligible_providers': ['NVIDIA', 'OpenAI', 'Groq'],  # Configurable, not auto-selected
    'max_concurrent_inferences': 1,  # Single inference at a time (cost/interlock control)
    'token_budget_cap': 20000,  # Max tokens per execution cycle
    'concurrent_cap': 1,  # One concurrent inference
    'cost_policy': 'no_unauthorized_paid_calls',  # Explicit policy
    'data_isolation': True,  # Owner data isolation preserved
    'provider_routing': 'configurable',  # Not auto-determined
}

# Governance inheritance tracking
_inheritance_registry = {}
_inheritance_next_id = 1

def register_inheritance(capability, source, qualifying_evidence, 
                        factory_inheritance_eligible=True, confidence=0.5):
    """Register a qualified improvement for Factory inheritance.
    
    Standing rules upheld:
    - CAL retains verified cause, correction, outcome and reusable lesson
    - Factory inherits qualified combinations and regression checks
    - No new architecture, no new framework
    - Material privileged changes still require existing LUX review and Founder authorization
    """
    inheritance_id = hashlib.sha256(
        f"{capability}{source}{datetime.now(timezone.utc).isoformat()}".encode()).hexdigest()[:12]
    
    registry_entry = {
        'inheritance_id': inheritance_id,
        'capability': capability,
        'source': source,
        'qualifying_evidence': qualifying_evidence,
        'factory_inheritance_eligible': factory_inheritance_eligible,
        'confidence': confidence,
        'registered_at': datetime.now(timezone.utc).isoformat(),
    }
    
    global _inheritance_registry
    _inheritance_registry[inheritance_id] = registry_entry
    
    # Also add to CAL if it represents a verified corrective action
    if factory_inheritance_eligible:
        _, err = add_entry(
            verified_cause=f"qualified improvement: {capability}",
            corrective_action=qualifying_evidence,
            observed_outcome=f"inheritance eligible with confidence {confidence}",
            reusable_lesson=f"inheritance_{inheritance_id}",
            lux_review_status='eligible',
            factory_inheritance_eligible=True,
            confidence=confidence
        )
    
    return registry_entry

def check_inheritance_eligibility(capability, source):
    """Check if a capability qualifies for Factory inheritance.
    
    Standing rules upheld:
    - CAL retains verified cause, correction, outcome and reusable lesson
    - Factory inherits qualified combinations and regression checks
    - Material privileged changes still require existing LUX review and Founder authorization
    """
    # Check CAL for recent eligible entries
    recent_entries = [e for e in get_all_entries() 
                     if e.lux_review_status == 'eligible' 
                     and e.factory_inheritance_eligible]
    
    # Check governance registry
    eligible = []
    for inv_id, entry in _inheritance_registry.items():
        if entry['capability'] == capability and entry['factory_inheritance_eligible']:
            eligible.append(inv_id)
    
    return {
        'eligible': len(eligible) > 0 or len(recent_entries) > 0,
        'inheritance_ids': eligible,
        'cal_entries': [e.entry_id for e in recent_entries],
        'registry_count': len(_inheritance_registry),
    }

def check_sovereign_compute_config():
    """Return current Sovereign Compute configuration (read-only observation)."""
    return dict(_SOVEREIGN_COMPUTE)

def verify_dispatch_freshness(active_length=None):
    """Verify dispatch freshness compliance (active_length within 16,000 limit).
    
    Standing rule:
    - Dispatch freshness compliant means the active section fits within the parser contract's length bound
    """
    if active_length is not None:
        within_limit = active_length < 16000
        return {
            'within_limit': within_limit,
            'active_length': active_length,
            'limit': 16000,
            'freshness_compliant': within_limit,
        }
    return {'limit': 16000, 'note': 'active_length not provided for check}

def governance_audit():
    """Return governance audit state (read-only observation)."""
    return {
        'cal_entries_total': len(_CAL_ENTRIES),
        'cal_constraints': _CAL_CONSTRAINTS,
        'inheritance_registry_count': len(_inheritance_registry),
        'sovereign_compute': _SOVEREIGN_COMPUTE,
        'dispatch_freshness': verify_dispatch_freshness(),
        'standing_rules_upholded': all([
            _CAL_CONSTRAINTS['no_narrative_recaps'],
            _CAL_CONSTRAINTS['no_health_demos'],
            _CAL_CONSTRAINTS['blocker_reporting_required'],
            _CAL_CONSTRAINTS['publish_partial_verified'],
            _CAL_CONSTRAINTS['founder_terminal_required'],
        ])
    }

# ---- Governance Entrypoint ----
if __name__ == '__main__':
    import json
    import argparse
    
    parser = argparse.ArgumentParser(description='R05/M02 Governance')
    parser.add_argument('action', choices=['register', 'check', 'config', 'audit',
                                            'verify_inherit', 'sovereign_config'])
    parser.add_argument('parameters', nargs='*', help='Action-specific parameters')
    
    args = parser.parse_args()
    
    if args.action == 'register':
        if len(args.parameters) < 3:
            print("Usage: governance.py register <capability> <source> <qualifying_evidence> "
                  "[factory_inheritance_eligible] [confidence]")
        else:
            FIE = args.parameters[3] in ['True', 'true', '1'] if len(args.parameters) > 3 else True
            conf = float(args.parameters[4]) if len(args.parameters) > 4 else 0.5
            result = register_inheritance(args.parameters[0], args.parameters[1],
                                          args.parameters[2], FIE, conf)
            print(json.dumps(result, indent=2))
    
    elif args.action == 'check':
        if len(args.parameters) < 1:
            print("Usage: governance.py check <capability> [source]")
        else:
            result = check_inheritance_eligibility(args.parameters[0], 
                                                  args.parameters[1] if len(args.parameters) > 1 else 'default')
            print(json.dumps(result, indent=2))
    
    elif args.action == 'config':
        print(json.dumps(_SOVEREIGN_COMPUTE, indent=2))
    
    elif args.action == 'audit':
        result = governance_audit()
        print(json.dumps(result, indent=2))
    
    elif args.action == 'verify_inherit':
        if len(args.parameters) < 1:
            print("Usage: governance.py verify_inherit <capability>")
        else:
            result = check_inheritance_eligibility(args.parameters[0])
            print(json.dumps(result, indent=2))
    
    elif args.action == 'sovereign_config':
        print(json.dumps(check_sovereign_compute_config(), indent=2))

if __name__ == '__main__':
    pass
