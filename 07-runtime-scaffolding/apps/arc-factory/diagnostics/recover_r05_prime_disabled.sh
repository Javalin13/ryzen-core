#!/usr/bin/env bash
# Incident-specific safe availability recovery. No enable, dependency sync,
# manual config write, state restore, telemetry deletion or new inference.
set -euo pipefail
umask 077
test "$(id -u)" = 0
cd /tmp
H=/home/prime/.hermes
R="$H/hermes-agent"
I="$H/installs/a98afbf556c9f9a8"
P="$I/pm-runtime"
EXE="$P/generations/ef20e75ed457423eab2aa4c39553a756/bin/python"
A=/var/backups/ryz3n-telemetry-20261215T100503Z-t37yrn9y/release-v0.1.10-RQb6WM/native-production-9vIZSU
NAME=ryz3n-cache-controller
POLICY=/opt/ryz3n-prime-control/autowake-canary.json
U=$(id -u prime)
ctl() {
  runuser -u prime -- env XDG_RUNTIME_DIR="/run/user/$U" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$U/bus" systemctl --user "$@"
}
guard() {
  test ! -e "$POLICY" && test ! -L "$POLICY" &&
  test ! -e "$I/publication.json" && test ! -L "$I/publication.json" &&
  cmp -s "$P/selected.json" "$A/pm-selected.before"
}
test -d "$A" && test ! -L "$A" && test "$(stat -c %u "$A")" = 0
test -x "$EXE"
test -f "$H/config.yaml" && test ! -L "$H/config.yaml"
test "$(ctl show hermes-gateway.service -p MainPID --value)" = 0
test "$(ctl show hermes-gateway.service -p ActiveState --value)" = inactive
guard
FACTS=$(unshare --net -- runuser -u prime -- env -i HOME=/home/prime HERMES_HOME="$H" PATH=/usr/bin:/bin \
  "$EXE" -I -B -c 'import sys; sys.path.insert(0,sys.argv[1]); from pm.paths import runtime_facts_path; print(runtime_facts_path())' "$R")
case "$FACTS" in "$I/"*|"$H/"*) ;; *) echo "BLOCKED: unexpected dependency facts path"; exit 1;; esac
test -f "$FACTS" && test ! -L "$FACTS"
cmp -s "$FACTS" "$A/runtime-facts.before" || { echo "BLOCKED: dependency facts differ"; exit 1; }
echo "JOURNAL / AUTO POLICY / DEPENDENCY FACTS / PM SELECTION: PASS"
# Baseline comes from protected incident evidence via stdin; never display config.
# Native YAML parser is run as PRIME, with home mounted read-only and no network.
CFG_HASH=$(timeout 60s unshare --mount --net --propagation private -- bash -c '
set -eu
mount --bind /home/prime /home/prime
mount -o remount,bind,ro /home/prime
exec runuser -u prime -- env -i HOME=/home/prime HERMES_HOME="$1" PATH=/usr/bin:/bin "$2" -I -B -c "$3" "$4"
' _ "$H" "$EXE" '
import sys, hashlib
from pathlib import Path
from copy import deepcopy
sys.path.insert(0,sys.argv[1])
from hermes_yaml import safe_load
from hermes_constants import get_hermes_home
from pm.runtime import is_runtime
from pm.plugins_state import dependency_homes
NAME="ryz3n-cache-controller"
def need(ok,msg):
    if not ok: raise ValueError(msg)
def normalized(doc,live=False):
    need(isinstance(doc,dict),"configuration is not a mapping")
    doc=deepcopy(doc)
    p=doc.setdefault("plugins",{})
    need(isinstance(p,dict),"plugins is not a mapping")
    for k in ("enabled","disabled"):
        val=p.get(k,[])
        need(isinstance(val,list) and all(isinstance(x,str) for x in val),"invalid selection list")
        if live:
            need(val.count(NAME)==(1 if k=="disabled" else 0),"observer is not explicitly disabled")
        other=sorted(x for x in val if x!=NAME)
        if other: p[k]=other
        else: p.pop(k,None)
    entries=p.get("entries",{})
    need(isinstance(entries,dict),"invalid entries mapping")
    if NAME in entries:
        grant=entries.pop(NAME)
        need(isinstance(grant,dict) and set(grant)=={"allow_tool_override"} and grant["allow_tool_override"] is False,"unexpected observer grant or settings")
    elif live:
        raise ValueError("explicit native tool-override denial missing")
    if entries: p["entries"]=entries
    else: p.pop("entries",None)
    if not p: doc.pop("plugins",None)
    return doc
def validate(before,after):
    need(normalized(before)==normalized(after,True),"unrelated config changed")
# Positive and negative fixtures use exact native structured false denial.
before={"model":{"provider":"fixture"},"plugins":{"enabled":["other"],"entries":{"other":{"x":1}}}}
after=deepcopy(before)
after["plugins"]["disabled"]=[NAME]
after["plugins"]["entries"][NAME]={"allow_tool_override":False}
validate(before,after)
for mode in ("true","integer","extra","enabled","other","missing"):
    bad=deepcopy(after)
    if mode=="true": bad["plugins"]["entries"][NAME]["allow_tool_override"]=True
    if mode=="integer": bad["plugins"]["entries"][NAME]["allow_tool_override"]=0
    if mode=="extra": bad["plugins"]["entries"][NAME]["extra"]=False
    if mode=="enabled": bad["plugins"]["enabled"].append(NAME)
    if mode=="other": bad["model"]["provider"]="changed"
    if mode=="missing": del bad["plugins"]["entries"][NAME]
    try: validate(before,bad)
    except ValueError: pass
    else: raise SystemExit("BLOCKED: recovery fixture incorrectly accepted")
print("RECOVERY VALIDATOR FIXTURES: 1 positive / 6 negative PASS",file=sys.stderr)
home=Path(get_hermes_home()).resolve()
need(home==Path("/home/prime/.hermes").resolve() and is_runtime(),"native runtime or profile mismatch")
need({Path(x).resolve() for x in dependency_homes()}=={home},"dependency scope changed")
raw=(home/"config.yaml").read_bytes()
try: validate(safe_load(sys.stdin.buffer.read().decode("utf-8-sig")),safe_load(raw.decode("utf-8-sig")))
except ValueError as exc: raise SystemExit("BLOCKED: "+str(exc))
print("OBSERVER DISABLED / OVERRIDE DENIED / OTHER CONFIG UNCHANGED: PASS",file=sys.stderr)
print(hashlib.sha256(raw).hexdigest())
' "$R" < "$A/config.before")
test "$CFG_HASH" = "$(sha256sum "$H/config.yaml" | cut -d' ' -f1)"
guard
cmp -s "$FACTS" "$A/runtime-facts.before"
test "$(ctl show hermes-gateway.service -p MainPID --value)" = 0
echo "=== RESTORE PRIME WITH OBSERVER DISABLED ==="
ctl start hermes-gateway.service
sleep 5
ctl is-active --quiet hermes-gateway.service
ctl show hermes-gateway.service -p MainPID -p ActiveState -p SubState
guard
cmp -s "$FACTS" "$A/runtime-facts.before"
test "$CFG_HASH" = "$(sha256sum "$H/config.yaml" | cut -d' ' -f1)"
echo "PRIME SERVICE / DISABLED OBSERVER RECOVERY: PASS"
echo "NO MANUAL CONFIG RESTORE; EXISTING TELEMETRY AND BACKUPS RETAINED"
echo "LIVE COMMUNICATION HEALTH AND R05 CHECKPOINT 8: NOT YET ACCEPTED"
