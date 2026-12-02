"""Hermes session-policy upgrade: shared candidate, no runtime side effects.

A new toolset cannot be applied to a session with a different frozen launch
policy. Only an explicit pre-query toolset mismatch permits a new attempt.
Existing sessions and memory are retained; recall across sessions is a separate
acceptance gate. Never retry a possibly executed user request here.
"""
RESUME_POLICY_REFUSAL = (
    "Resume retains gateway session policy; creation overrides are unsupported on resume."
)


def requires_new_session(returncode: int, stderr: str, resumed: bool) -> bool:
    return (
        returncode != 0
        and resumed
        and RESUME_POLICY_REFUSAL in stderr
        and "--toolsets" in stderr
    )

import os
import subprocess
from pathlib import Path


def request_prompt_refresh(cli, profile_home, *, previous_digest, approved_digest,
                           runner=subprocess.run):
    """Request a native refresh after an authorized and verified briefing update.

    The caller must verify installed bytes and the intended profile beforehand.
    Never invoke as root. No model call, session deletion or new authorization.
    """
    import re
    for digest in (previous_digest, approved_digest):
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("expected SHA-256 digests")
    if previous_digest == approved_digest:
        return "unchanged"
    if os.geteuid() == 0:
        raise PermissionError("use the existing ARC service identity")
    home = Path(profile_home)
    executable = Path(cli)
    if not home.is_absolute() or home.resolve() != home or not home.is_dir():
        raise ValueError("explicit canonical profile home required")
    if home.stat().st_uid != os.geteuid():
        raise PermissionError("profile belongs to another identity")
    if not executable.is_absolute() or not executable.is_file():
        raise ValueError("explicit installed Hermes CLI required")
    env = {"HOME": str(home), "HERMES_HOME": str(home),
           "PATH": str(executable.parent) + ":/usr/bin:/bin", "LANG": "C.UTF-8"}
    try:
        result = runner([str(executable), "sessions", "refresh-prompts"],
                        cwd=str(home), env=env, capture_output=True, text=True,
                        timeout=45, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "blocked"
    return "refresh_requested" if result.returncode == 0 else "blocked"
