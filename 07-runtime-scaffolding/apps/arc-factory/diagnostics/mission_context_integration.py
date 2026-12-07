#!/usr/bin/env python3
"""Reviewed-source candidate: construct a shell-safe publisher example at ingress.

Does not change authentication, freshness checks, native tool policy or receipt
verification. Not a deployed native tool. The caller must pass the actual admitted
cycle, base and checkout, not model-generated values.
"""
import shlex
from mission_context import MissionContext

def publisher_instruction(cycle, base, checkout):
    ctx = MissionContext.from_checkout(cycle, base, checkout)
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
    print("PASS: pinned publisher instruction; no execution or publication")

if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--selftest"]:
        raise SystemExit("Use --selftest")
    selftest()
