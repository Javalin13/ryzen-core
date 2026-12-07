#!/usr/bin/env python3
"""Local-only OMEGA diagnostic baseline; no raw log content, network or mutations."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

RULES = (
    ("alignment_block", "RYZ3N material tool dispatch blocked"),
    ("report_missing", "nonempty reviewed report"),
    ("correlation_missing", "full consumed commit and blob required"),
    ("shell_placeholder", "placeholder: No such file or directory"),
    ("shell_syntax", "missing command"),
)
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:,\d+)?")
DONE = re.compile(r"\btool ([a-zA-Z0-9_]+) completed \(([0-9.]+)s, \d+ chars\)", re.I)
ERROR = re.compile(r"\bTool ([a-zA-Z0-9_]+) returned error \(([0-9.]+)s\)", re.I)

def audit(paths, day):
    seen = set()
    counts = Counter()
    outcomes = Counter()
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                stamp = STAMP.match(line)
                if not stamp or not line.startswith(day):
                    continue
                match = ERROR.search(line) or DONE.search(line)
                category = next((name for name, phrase in RULES if phrase in line), None)
                if not match and not category:
                    continue
                event = (stamp.group(), match.group(1).lower() if match else "", category or "", bool(ERROR.search(line)))
                if event in seen:
                    continue
                seen.add(event)
                if category:
                    counts[category] += 1
                if match:
                    outcomes["error" if ERROR.search(line) else "completed_log"] += 1
    return {"schema": "omega.audit.v1", "day": day, "categories": dict(counts),
            "observed_log_outcomes": dict(outcomes),
            "limitations": "Deduplicated log observations, not mission-correlated events or functional acceptance."}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--day", required=True)
    parser.add_argument("--logs", type=Path, default=Path.home()/".hermes/logs")
    args = parser.parse_args()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.day):
        parser.error("day must be YYYY-MM-DD")
    paths = [p for p in (args.logs/"agent.log", args.logs/"agent.log.1", args.logs/"errors.log") if p.is_file()]
    if not paths:
        parser.error("no expected log files")
    print(json.dumps(audit(paths, args.day), sort_keys=True))

if __name__ == "__main__":
    main()
