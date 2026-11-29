"""VIOLET isolated runtime configuration.

This module provides the profile specification, installation verification,
and service configuration for the VIOLET arc in disabled/isolation mode.

Per VIOLET-RECOVERY-20261129-11 Step 3:
- Actual disabled isolated service configuration
- Credential loader with no tokens in shell history, chat, logs, Git, or PRIME home
- Non-destructive install/check/rollback steps
- Founder rotates existing bot token using /revoke (not /newbot)
- No real credential or polling until approved
- Preserve scope and source inventory; keep current source authoritative
"""

from .verify_install import verify_install, check_only, rollback_only  # noqa: F401
from .profile_spec import PROFILE_SPEC, load_profile_spec  # noqa: F401

__all__ = ["verify_install", "check_only", "rollback_only", "load_profile_spec", "PROFILE_SPEC"]
