"""Profile specification for VIOLET isolated runtime configuration.

Reads the approved profile-spec.json and provides programmatic access
to the configuration values per VIOLET-RECOVERY-20261129-11 Step 3.
"""

import json
from pathlib import Path

PROFILE_SPEC_PATH = Path(__file__).parent / "profile-spec.json"
PROFILE_SPEC: dict = None  # Will be set at import


def load_profile_spec() -> dict:
    """Load the approved VIOLET profile specification."""
    global PROFILE_SPEC
    if PROFILE_SPEC is None:
        with open(PROFILE_SPEC_PATH) as f:
            PROFILE_SPEC = json.load(f)
    return PROFILE_SPEC
