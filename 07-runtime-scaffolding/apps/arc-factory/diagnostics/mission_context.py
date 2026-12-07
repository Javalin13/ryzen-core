#!/usr/bin/env python3
"""Candidate: bind publisher arguments to an explicitly selected pinned mission checkout.

No authority grant, no automatic discovery of latest mission, no shell evaluation.
Production integration must supply the context from authenticated ingress.
"""
from dataclasses import dataclass
import re
import subprocess
from pathlib import Path

HEX = re.compile(r"[0-9a-f]{40}")
MISSION = re.compile(r"mission-[0-9a-f]{32}")
STATUSES = frozenset(("GREEN", "AMBER", "RED", "BLOCKED"))

@dataclass(frozen=True)
class MissionContext:
    cycle: str
    base: str
    blob: str

    def __post_init__(self):
        if not MISSION.fullmatch(self.cycle) or not HEX.fullmatch(self.base) or not HEX.fullmatch(self.blob):
            raise ValueError("invalid pinned mission correlation")

    @classmethod
    def from_checkout(cls, cycle, base, checkout):
        def git(*args):
            return subprocess.check_output(
                ["/usr/bin/git", "-C", str(checkout), *args],
                stderr=subprocess.PIPE, timeout=30, text=True).strip()
        if not MISSION.fullmatch(cycle) or not HEX.fullmatch(base):
            raise ValueError("invalid mission identity")
        if git("rev-parse", "HEAD") != base:
            raise ValueError("checkout does not match admitted base")
        return cls(cycle, base, git("rev-parse", base + ":TO_PRIME.md"))

    def publication(self, status, report):
        if status not in STATUSES:
            raise ValueError("invalid report status")
        if not isinstance(report, str) or not report.strip():
            raise ValueError("report must be nonempty")
        data = report.strip().encode("utf-8")
        if len(data) > 131072 or any(ord(c) < 32 and c not in "\n\r\t" for c in report):
            raise ValueError("invalid report size or control characters")
        if re.search(r"(?im)^## MASTER-EXECUTION-RECEIPT ", report):
            raise ValueError("reserved receipt heading")
        return (["/usr/bin/python3", "-I", "/opt/ryz3n-prime-control/bridge_sync.py",
                 "publish", "--base", self.base, "--blob", self.blob,
                 "--id", self.cycle, "--status", status], data)

def selftest():
    from unittest.mock import patch
    cycle, base, blob = "mission-" + "a"*32, "b"*40, "c"*40
    with patch("subprocess.check_output", side_effect=[base, blob]):
        ctx = MissionContext.from_checkout(cycle, base, Path("/unused"))
    argv, data = ctx.publication("AMBER", "Actual evidence")
    assert argv[-8:] == ["--base", base, "--blob", blob, "--id", cycle, "--status", "AMBER"]
    assert data == b"Actual evidence"
    for status, report in [("AMBER", ""), ("AMBER", "   "), ("UNKNOWN", "x"),
                           ("AMBER", "x"*131073), ("AMBER", "x\x00"),
                           ("AMBER", "## MASTER-EXECUTION-RECEIPT bad")]:
        try:
            ctx.publication(status, report)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid publication accepted")
    with patch("subprocess.check_output", return_value="d"*40):
        try:
            MissionContext.from_checkout(cycle, base, Path("/unused"))
        except ValueError:
            pass
        else:
            raise AssertionError("mismatched checkout accepted")
    print("PASS: mission correlation and report validation; no publication performed")

if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--selftest"]:
        raise SystemExit("Candidate library: use --selftest")
    selftest()
