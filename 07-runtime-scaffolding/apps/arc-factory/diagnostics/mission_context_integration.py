#!/usr/bin/env python3
"""Reviewed-source candidate: construct a shell-safe publisher example at ingress.

Does not change authentication, freshness checks, native tool policy or receipt
verification. Not a deployed native tool. The caller must pass the actual admitted
cycle, base and checkout, not model-generated values.
"""
import shlex
import json
import re
import stat
from pathlib import Path
from mission_context import MissionContext

AGENT_PUBLISHED = "agent_published"
RUNNER_PUBLISHED = "runner_published"

def parse_publication_policy(raw):
    """Only exact, reviewed directive blobs can select runner-owned publication."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate publication policy entry")
            result[key] = value
        return result
    if len(raw) > 16384:
        raise ValueError("publication policy too large")
    data = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(data, dict) or any(
            not re.fullmatch(r"[a-f0-9]{40}", key)
            or value != RUNNER_PUBLISHED for key, value in data.items()):
        raise ValueError("invalid publication policy")
    return data


def select_publication_mode(blob, policy_path=Path(
        "/opt/ryz3n-prime-control/publication_modes.json")):
    """Root-owned policy is an execution-mode choice, never an authority grant."""
    if not re.fullmatch(r"[a-f0-9]{40}", blob):
        raise ValueError("invalid directive blob")
    policy_path = Path(policy_path)
    parent = policy_path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022:
        raise PermissionError("untrusted publication policy directory")
    try:
        info = policy_path.lstat()
    except FileNotFoundError:
        return AGENT_PUBLISHED
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise PermissionError("untrusted publication policy")
    with policy_path.open("rb") as stream:
        raw = stream.read(16385)
    return parse_publication_policy(raw).get(blob, AGENT_PUBLISHED)


def publisher_instruction(cycle, base, checkout, *, publication_mode=AGENT_PUBLISHED):
    """Use exactly one publication owner selected by the trusted host.

    Never derive publication_mode from model text or grant new authority.
    Caller must remove any competing generic publisher instructions from its
    prompt. Existing receipt verification and refusal paths remain mandatory.
    """
    if publication_mode not in (AGENT_PUBLISHED, RUNNER_PUBLISHED):
        raise ValueError("unknown publication ownership")
    ctx = MissionContext.from_checkout(cycle, base, checkout)
    if publication_mode == RUNNER_PUBLISHED:
        return (
            "The reviewed runner owns publication for this admitted mission. "
            "Invoke the reviewed runner once using its pinned arguments. "
            "After the runner returns, report its actual result. "
            "Do not invoke the publisher separately, overwrite a receipt, "
            "retry an uncertain effect, or invent completion. "
            "The native gateway independently verifies the exact receipt. "
            "If the runner fails, preserve artifacts and report the blocker."
        )
    argv, _ = ctx.publication("AMBER", "example")
    # Use a fixed command prefix and a concrete, nonempty illustrative report.
    # Actual report and status must reflect observed execution, never the example.
    prefix = shlex.join(argv[:-2])
    return (
        "Publisher correlation is already resolved by the mission controller. "
        "After actual work, provide your own sanitized factual report and actual status. "
        "Do not publish this illustrative report. "
        "Use terminal with a command of the following form, replacing the report text "
        "and status with your actual evidence and disposition:\n"
        "printf '%s\\n' 'Actual factual evidence here' | " + prefix + " --status AMBER\n"
        "Never use angle-bracket placeholders or omit stdin. "
        "Receipt verification is unchanged."
    )

def selftest():
    from unittest.mock import patch
    cycle, base, blob = "mission-"+"a"*32, "b"*40, "c"*40
    with patch("subprocess.check_output", side_effect=[base, blob]):
        instruction = publisher_instruction(cycle, base, "/unused")
    assert "--base "+base in instruction
    assert "--blob "+blob in instruction
    assert "--id "+cycle in instruction
    assert "printf" in instruction
    assert "Do not publish this illustrative report" in instruction
    with patch("subprocess.check_output", side_effect=[base, blob]):
        owned = publisher_instruction(cycle, base, "/unused",
                                      publication_mode=RUNNER_PUBLISHED)
    assert "Do not invoke the publisher separately" in owned
    assert "bridge_sync.py" not in owned
    assert "independently verifies" in owned
    try:
        publisher_instruction(cycle, base, "/unused", publication_mode="unknown")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown publication mode accepted")
    print("PASS: pinned publisher instruction and exclusive ownership; no execution or publication")

if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--selftest"]:
        raise SystemExit("Use --selftest")
    selftest()
