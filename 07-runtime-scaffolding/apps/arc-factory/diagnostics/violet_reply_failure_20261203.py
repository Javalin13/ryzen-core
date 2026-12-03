#!/usr/bin/env python3
"""One-time read-only VIOLET gateway incident classifier. Never emits log content."""
import collections
import datetime
import json
import os
import re
import subprocess
import sys

SINCE = "2026-12-03 08:33:00 UTC"
UNTIL = "2026-12-03 08:44:00 UTC"
RULES = {
    "provider_auth": r"\b(?:401|403)\b|authenticationerror|invalid.api.key|unauthorized|permissiondeniederror",
    "provider_rate_or_quota": r"\b429\b|ratelimiterror|rate.limit|quota.exceeded|insufficient.quota",
    "provider_billing": r"\b402\b|payment.required|billing.error",
    "provider_model": r"model.not.found|unsupported.model|model.not.available",
    "provider_network": r"apiconnectionerror|apitimeouterror|connecttimeout|readtimeout|connection.refused|network.is.unreachable",
    "provider_server": r"\b(?:500|502|503|504)\b|internalservererror|service.unavailable",
    "tool_policy": r"toolset.policy|toolset.*(?:mismatch|changed)|tool.*(?:not.allowed|dispatch.*fail)",
    "session_database": r"sqlite_cantopen|database.is.locked|unable.to.open.database|sqlite3\.\w+error",
    "local_permission": r"permissionerror|permission.denied|errno 13",
    "local_missing_file": r"filenotfounderror|no.such.file|errno 2",
    "python_type": r"\btypeerror\b|\battributeerror\b|\bkeyerror\b|\bvalueerror\b|\bimporterror\b|\bmodulenotfounderror\b",
    "reply_delivery": r"telegram.*(?:send.*fail|bad.request|forbidden)|sendmessage.*(?:fail|error)",
    "generic_failure": r"couldn.t.finish.this.reply|traceback|exception|error",
}
PATTERNS = {k: re.compile(v, re.I) for k,v in RULES.items()}

def classify(message):
    hits = [k for k,p in PATTERNS.items() if p.search(message)]
    if len(hits) > 1 and "generic_failure" in hits:
        hits.remove("generic_failure")
    return hits

def run(*args):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, timeout=30, check=True,
                          env={"PATH":"/usr/bin:/bin","LANG":"C","SYSTEMD_PAGER":"cat"}).stdout

def main():
    if os.geteuid() != 0:
        raise PermissionError()
    units = run("/usr/bin/systemctl","list-units","--all","--type=service","--no-legend","--plain","--no-pager")
    selected = []
    for line in units.splitlines():
        fields = line.split()
        if not fields:
            continue
        unit = fields[0]
        if not re.fullmatch(r"[a-zA-Z0-9_.@-]+\.service", unit) or "violet" not in unit.lower():
            continue
        user = run("/usr/bin/systemctl","show",unit,"--property=User","--value").strip()
        if user == "violet" and ("gateway" in unit.lower() or "hermes" in unit.lower()):
            selected.append(unit)
    if len(selected) != 1:
        print("BLOCKED: gateway unit not uniquely identified; matching units=%d" % len(selected))
        return 2
    unit = selected[0]
    state = run("/usr/bin/systemctl","show",unit,"--property=ActiveState","--value").strip()
    print("gateway_active=" + ("yes" if state == "active" else "no"))
    raw = run("/usr/bin/journalctl","--unit",unit,"--since",SINCE,"--until",UNTIL,
              "--no-pager","--output=json","--lines=5000","--quiet")
    counts = collections.Counter()
    records = 0
    for line in raw.splitlines():
        row = json.loads(line)
        msg = row.get("MESSAGE","")
        if not isinstance(msg,str):
            continue
        records += 1
        counts.update(classify(msg))
    print("journal_records=%d" % records)
    for key in RULES:
        if counts[key]:
            print("%s=%d" % (key,counts[key]))
    print("CLASSIFICATION_COMPLETE" if counts else "INCONCLUSIVE: no matching error categories; inspect native gateway error log locally")
    print("No changes made; counts are hints, not confirmed root cause.")
    return 0

def selftest():
    assert "provider_rate_or_quota" in classify("RateLimitError: 429")
    assert "session_database" in classify("sqlite3.OperationalError: database is locked")
    assert "python_type" in classify("TypeError: fixture")
    assert classify("ordinary message") == []
    assert "generic_failure" in classify("Traceback")
    print("SELFTEST_PASS")

if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--selftest"]:
            selftest()
        elif not sys.argv[1:]:
            sys.exit(main())
        else:
            sys.exit(2)
    except Exception as exc:
        print("BLOCKED: " + type(exc).__name__)
        sys.exit(1)
