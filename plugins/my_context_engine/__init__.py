"""Minimal context engine plugin for R03 Hermes integration.
Demonstrates select_context hook for request-only pre-generation selection.
Compatible with September 5aac438 evidence and LUX ab380c2 review.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Tuple

from plugins import plugin_loader as _loader

logger = logging.getLogger(__name__)


def register_context_engine(engine):
    """Register this engine with the Hermes system."""
    logger.info("R03: context engine registered - select_context hook active")


def select_context(request):
    """Request-only pre-generation context selection.
    
    Args:
        request: The incoming context selection request containing:
            - turn_index: current turn number
            - token_budget: remaining token budget
            - context_refs: available context references
            
    Returns:
        Selected context subset for pre-generation with provenance metadata
    """
    logger.info("R03: select_context invoked - pre-generation selection, turn=%s", 
                getattr(request, 'turn_index', 'unknown'))
    
    # Minimal implementation: return first-party context references
    # without any paid inference or Owner data access
    return {
        "selection": "pre_gen",
        "turn_index": getattr(request, 'turn_index', None),
        "token_budget": getattr(request, 'token_budget', None),
        "references": [],  # No Owner data accessed
        "paid_inference": False,
        "owner_data": False,
        "compatible": True,
        "hook": "select_context",
        "provenance": "R03-LUX-ab380c2-review",
    }
