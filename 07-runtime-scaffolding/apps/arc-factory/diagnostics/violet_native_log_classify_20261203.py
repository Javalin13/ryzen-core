#!/usr/bin/env python3
"""Read-only, as violet. Incident journal was empty; classify native log tails.
No log messages, private identifiers, paths from messages or credentials emitted.
"""
import os, pwd, re, stat, sys
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

BASE=Path("/var/lib/violet/.hermes")
DIRS=(BASE/"profiles/violet/logs",BASE/"logs",BASE/"profiles/violet")
RULES={
 "toolset_policy":r"toolset.{0,80}(?:policy|mismatch|changed|frozen)|(?:policy|mismatch).{0,80}toolset",
 "session_db":r"sqlite3\.\w+Error|SQLITE_CANTOPEN|database is locked|unable to open database",
 "provider_auth":r"AuthenticationError|PermissionDeniedError|invalid.api.key|(?:status(?:_code)?|HTTP|Error code)[ :='-]+(?:401|403)\b",
 "provider_limit":r"RateLimitError|insufficient.quota|quota.exceeded|(?:status(?:_code)?|HTTP|Error code)[ :='-]+429\b",
 "provider_billing":r"payment.required|billing.error|(?:status(?:_code)?|HTTP|Error code)[ :='-]+402\b",
 "provider_model":r"model.not.found|unsupported.model|model.not.available",
 "provider_request":r"BadRequestError|UnprocessableEntityError|(?:status(?:_code)?|HTTP|Error code)[ :='-]+(?:400|422)\b",
 "provider_network":r"APIConnectionError|APITimeoutError|ConnectTimeout|ReadTimeout|connection refused",
 "provider_server":r"InternalServerError|(?:status(?:_code)?|HTTP|Error code)[ :='-]+(?:500|502|503|504)\b",
 "permission":r"PermissionError|Permission denied",
 "missing_file":r"FileNotFoundError|No such file or directory",
 "TypeError":r"\bTypeError\b",
 "AttributeError":r"\bAttributeError\b",
 "KeyError":r"\bKeyError\b",
 "ValueError":r"\bValueError\b",
 "RuntimeError":r"\bRuntimeError\b",
 "ImportError":r"\b(?:ImportError|ModuleNotFoundError)\b",
 "delivery":r"telegram.{0,80}(?:send.{0,30}fail|forbidden)|sendMessage.{0,30}error",
}
PAT={k:re.compile(v,re.I) for k,v in RULES.items()}
STAMP=re.compile(r"\b2026-12-03[ T](?:08|09):[0-5]\d:[0-5]\d")
def hits(s):return [k for k,p in PAT.items() if p.search(s)]
def main():
    uid=pwd.getpwnam("violet").pw_uid
    if os.geteuid()!=uid or uid==0:raise PermissionError()
    found=0
    for idx,d in enumerate(DIRS,1):
        if not d.is_dir() or d.resolve()!=d:continue
        for p in sorted(d.iterdir()):
            if not re.fullmatch(r"(?:gateway|errors?|agent|hermes|debug|runtime)(?:[-_.][a-zA-Z0-9_-]+)*\.log(?:\.\d+)?",p.name,re.I):continue
            if p.resolve()!=p:continue
            fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,"rb") as f:
                st=os.fstat(f.fileno())
                if st.st_uid!=uid or not stat.S_ISREG(st.st_mode):continue
                f.seek(max(0,st.st_size-256*1024))
                lines=f.read(256*1024).decode("utf-8","replace").splitlines()
            found+=1
            print("log=%d/%s mtime_utc=%s" %(idx,p.name,datetime.fromtimestamp(st.st_mtime,timezone.utc).isoformat()))
            timestamp="unverified"
            events=[]
            for line in lines:
                t=STAMP.search(line)
                if t:timestamp=t.group()
                for key in hits(line):events.append((timestamp,key))
            if not events:print("no_matching_categories")
            else:
                print("tail_categories="+",".join("%s:%d"%x for x in Counter(k for _,k in events).most_common()))
                for t,k in events[-15:]:print("recent_match=%s %s"%(t,k))
    print("logs_examined=%d"%found)
    print("READ_ONLY_COMPLETE; tail matches are clues, not incident attribution")
if __name__=="__main__":
    try:
        if sys.argv[1:]==["--selftest"]:
            assert hits("AuthenticationError: fixture")==["provider_auth"]
            assert "toolset_policy" in hits("toolset policy mismatch")
            assert hits("ordinary fixture")==[]
            print("SELFTEST_PASS")
        elif not sys.argv[1:]:main()
        else:sys.exit(2)
    except Exception as e:
        print("BLOCKED: "+type(e).__name__)
        sys.exit(1)
