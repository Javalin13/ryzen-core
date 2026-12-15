#!/usr/bin/env bash
# Founder-authorized PRIME-only v0.1.10. Native selection transaction and inverse.
# Cooperative maintenance: no other PRIME command, update, or config writer.
# Never restore YAML/facts manually, never delete telemetry, never enable AutoWake.
set -euo pipefail
umask 077
test "$(id -u)" = 0
cd /tmp
H=/home/prime/.hermes
R="$H/hermes-agent"
I="$H/installs/a98afbf556c9f9a8"
P="$I/pm-runtime"
GEN=ef20e75ed457423eab2aa4c39553a756
EXE="$P/generations/$GEN/bin/python"
PY="$H/tools/python-3.14.9+20261021-linux-x64/bin/python3.14"
PKG="$I/environments/35dacd25591449c2885299383baed187/venv/lib/python3.14/site-packages"
B=/var/backups/ryz3n-telemetry-20261215T100503Z-t37yrn9y
NAME=ryz3n-cache-controller
TARGET="$H/plugins/$NAME"
POLICY=/opt/ryz3n-prime-control/autowake-canary.json
U=$(id -u prime)
ctl() {
  runuser -u prime -- env XDG_RUNTIME_DIR="/run/user/$U" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$U/bus" systemctl --user "$@"
}
guard_policy() { test ! -e "$POLICY" && test ! -L "$POLICY"; }
guard_idle() {
  python3 -B - "$H" <<'PYCODE'
import sqlite3,sys
from pathlib import Path
h=Path(sys.argv[1])
terminal={"terminal","completed","failed","cancelled","canceled","rejected","aborted","finished","succeeded"}
for path,table,col,allowed in [
 (h/"state.db","session_admissions","status",terminal),
 (h/"state.db","worker_executions","status",terminal),
 (h/"ryz3n-autobridge/master-claims.sqlite3","wake_claims","state",{"receipted"})]:
    assert path.is_file() and not path.is_symlink()
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        rows=db.execute(f"SELECT {col},count(*) FROM {table} GROUP BY {col}").fetchall()
    if any(s not in allowed for s,n in rows):
        raise SystemExit("BLOCKED: active or unknown "+table+" state")
print("IDLE STATE CHECK: PASS")
PYCODE
}
D=$(python3 -B - "$B" <<'PYCODE'
import sys
from pathlib import Path
p=Path(sys.argv[1])
matches=[d for d in p.glob("release-v0.1.10-*") if d.is_dir() and not d.is_symlink()]
assert len(matches)==1
d=matches[0]
assert d.stat().st_uid==0 and not d.stat().st_mode & 0o077
print(d)
PYCODE
)
(cd "$D"; sha256sum -c SHA256SUMS)
test "$(git hash-object "$D/plugin/__init__.py")" = 23b564ecedb5c5b3d2fdf7ad46c2804c0762dc95
test "$(git hash-object "$D/plugin/plugin.yaml")" = 5c6d3f084cd14550f9b5a3148867ba98dd228e03
test -f "$H/config.yaml" && test ! -L "$H/config.yaml"
cmp -s "$H/config.yaml" "$D/config.yaml.before" || { echo "BLOCKED: configuration drift"; exit 1; }
test ! -e "$TARGET" && test ! -L "$TARGET"
test ! -L "$H/plugins"
if [ -e "$H/plugins" ]; then
  test -d "$H/plugins" && test "$(stat -c %u "$H/plugins")" = "$U"
fi
guard_policy
ctl is-active --quiet hermes-gateway.service
PID=$(ctl show hermes-gateway.service -p MainPID --value)
test "$PID" = 2193
test "$PY" -ef "/proc/$PID/exe"
test -x "$EXE"
guard_idle
python3 -B - "$H" "$U" <<'PYCODE'
import sys,stat
from pathlib import Path
h=Path(sys.argv[1]); uid=int(sys.argv[2])
for p,directory in [(h/"ryz3n-telemetry",True),(h/"ryz3n-telemetry/cache-controller-shadow.jsonl",False)]:
    if not p.exists() and not p.is_symlink(): continue
    s=p.lstat()
    assert s.st_uid==uid and not s.st_mode & 0o077 and (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)), "BLOCKED: telemetry path requires preservation review"
PYCODE

A=$(mktemp -d "$D/native-production-XXXXXX")
S=$(runuser -u prime -- mktemp -d /tmp/ryz3n-native-production-XXXXXX)
STOPPED=0
CREATED=0
ATTEMPTED=0
# Execute reviewed native CLI handler in the actual PRIME home with the
# already-installed application dependencies. Network isolated; PM uses its
# own selected runtime, its own lock, selection publication and recovery.
native() {
  local action="$1"
  timeout 120s unshare --net -- runuser -u prime -- env -i \
    HOME=/home/prime HERMES_HOME="$H" TMPDIR="$S" PATH=/usr/bin:/bin \
    "$PY" -I -B - "$R" "$PKG" "$action" <<'PYCODE'
import sys,inspect
from pathlib import Path
sys.path[:0]=sys.argv[1:3]
from hermes_cli.plugins_cmd import cmd_enable,cmd_disable
from hermes_constants import get_hermes_home
assert Path(get_hermes_home()).resolve()==Path("/home/prime/.hermes").resolve()
action=sys.argv[3]
fn=cmd_enable if action=="enable" else cmd_disable
assert Path(inspect.getsourcefile(fn)).resolve()==(Path(sys.argv[1])/"hermes_cli/plugins_cmd.py").resolve()
if action=="enable": fn("ryz3n-cache-controller",allow_tool_override=False)
elif action=="disable": fn("ryz3n-cache-controller")
else: raise SystemExit("invalid action")
PYCODE
}
# The actual native PM, not a YAML editor. Validate no-rebuild inputs against
# the *installed* target and actual native config immediately before each
# operation. Read-only mount and isolated network.
plan() {
  local action="$1"
  timeout 90s unshare --mount --net --propagation private -- bash -c '
set -eu
mount --bind /home/prime /home/prime
mount -o remount,bind,ro /home/prime
exec runuser -u prime -- env -i HOME=/home/prime HERMES_HOME="$1" TMPDIR="$2" PATH=/usr/bin:/bin "$3" -I -B - "$4" "$5" "$6"
' _ "$H" "$S" "$EXE" "$R" "$P" "$action" <<'PYCODE'
import sys,json,hashlib
from pathlib import Path
root,pmroot=map(Path,sys.argv[1:3]); action=sys.argv[3]
sys.path.insert(0,str(root))
from pm.runtime import is_runtime
from pm import paths
from pm.environments import install_state_dir,refuse_dependency_change
from pm.plugins_state import read_home_selection,dependency_homes
from pm.publication import PluginSelection,candidate_members,validate_manifest
from pm.plugin_inputs import Selection
from pm.install import Facts,get_package,_feature_policy,_target_selection,_runtime_state_matches,_without_new_declines,_refuse_declined
from pm.carried_extras import with_pre_pm_baseline
from hermes_constants import get_hermes_home
def need(test,msg):
    if not test: raise SystemExit("BLOCKED: "+msg)
home=Path(get_hermes_home()).resolve()
name="ryz3n-cache-controller"
need(home==Path("/home/prime/.hermes").resolve(),"home mismatch")
need(paths.repo_root().resolve()==root.resolve(),"checkout mismatch")
install=install_state_dir(root)
need((install/"pm-runtime").resolve()==pmroot.resolve(),"install mismatch")
selected=json.loads((pmroot/"selected.json").read_text())
need(Path(sys.prefix).resolve()==(pmroot/selected["generation"]).resolve() and is_runtime(),"PM generation drift")
refuse_dependency_change()
need(not (install/"publication.json").exists() and not (install/"publication.json").is_symlink(),"unresolved publication journal")
need({Path(p).resolve() for p in dependency_homes()}=={home},"dependency home scope changed")
manifest=validate_manifest(home/"plugins"/name)
need(manifest.get("name")==name and str(manifest.get("version"))=="0.1.10","manifest mismatch")
config=read_home_selection(home) or {}
plugins=config.get("plugins") or {}
enabled=set(plugins.get("enabled") or ())
disabled=set(plugins.get("disabled") or ())
if action=="enable":
    enabled.add(name); disabled.discard(name)
elif action=="disable":
    enabled.discard(name); disabled.add(name)
else: raise SystemExit("invalid action")
data={"home":str(home),"enabled":sorted(enabled),"disabled":sorted(disabled),
      "extra_dirs":[],"settled":[name],
      "expected_config":hashlib.sha256((home/"config.yaml").read_bytes()).hexdigest()}
proposal=Selection(data); change=PluginSelection(data)
need(change.members==candidate_members(),"dependency membership changed")
facts=Facts(paths.runtime_facts_path(),strict=True); fact=facts.get("venv") or {}
need(isinstance(fact.get("extras"),list) and bool(fact.get("stamp")),"missing dependency facts")
package=get_package("venv")
shipped,frozen=_feature_policy(None,repair=False)
need(frozen is None,"frozen feature policy")
extras,carried,automatic=with_pre_pm_baseline(package,None,carried=None,automatic=[],plugins=proposal)
extras=_without_new_declines(package,extras,automatic)
_refuse_declined(package,extras,explicit=True)
_,stamp,_=_target_selection(package,fact,extras=extras,inputs={"plugin_dirs":change.members},
                             repair=False,shipped=shipped,frozen=frozen)
need(_runtime_state_matches(fact,stamp),"dependency rebuild required")
print("NATIVE NO-REBUILD "+action.upper()+": PASS")
PYCODE
}
# Validate native selection, unchanged non-target settings and unchanged
# committed dependency facts. Never print YAML, credentials or facts.
state() {
  local action="$1"
  unshare --net -- runuser -u prime -- env -i HOME=/home/prime HERMES_HOME="$H" PATH=/usr/bin:/bin \
    "$EXE" -I -B - "$R" "$S/config.before" "$action" <<'PYCODE'
import sys
from pathlib import Path
from copy import deepcopy
sys.path.insert(0,sys.argv[1])
from hermes_yaml import safe_load
from hermes_constants import get_hermes_home
from pm import paths
from pm.environments import install_state_dir
name="ryz3n-cache-controller"; action=sys.argv[3]
home=Path(get_hermes_home())
assert not (install_state_dir(Path(sys.argv[1]))/"publication.json").exists(),"unresolved native journal"
before=safe_load(Path(sys.argv[2]).read_text()) or {}
after=safe_load((home/"config.yaml").read_text()) or {}
assert isinstance(before,dict) and isinstance(after,dict)
p=after.get("plugins") or {}
en=p.get("enabled") or []; dis=p.get("disabled") or []
assert isinstance(en,list) and isinstance(dis,list)
if action=="enable":
    assert en.count(name)==1 and name not in dis,"target not enabled"
elif action=="disable":
    assert name not in en and name in dis,"target not disabled"
else: raise SystemExit("invalid state")
# Normalize native ordering of selection lists; remove only target-specific
# selection and explicit restrictive grant values, rejecting other changes.
def normalize(doc):
    doc=deepcopy(doc)
    pl=doc.setdefault("plugins",{})
    assert isinstance(pl,dict)
    for k in ("enabled","disabled"):
        val=pl.pop(k,[]) or []
        assert isinstance(val,list)
        others=sorted(x for x in val if x!=name)
        if others: pl[k]=others
    def clean(obj,path=()):
        if isinstance(obj,dict):
            out={}
            for k,v in obj.items():
                if k==name and any("plugin" in str(s).lower() or "grant" in str(s).lower() or "capabilit" in str(s).lower() or "override" in str(s).lower() for s in path):
                    # Only absence, False or empty grant containers are accepted.
                    assert v is None or v is False or v==[] or v=={}, "unexpected target privilege or settings"
                    continue
                new=clean(v,path+(k,))
                if new=={} and v!={} and any("grant" in str(s).lower() or "capabilit" in str(s).lower() or "override" in str(s).lower() for s in path+(k,)):
                    continue
                out[k]=new
            return out
        if isinstance(obj,list): return [clean(x,path) for x in obj]
        return obj
    if not pl: doc.pop("plugins",None)
    result=clean(doc)
    if result.get("plugins")=={}: result.pop("plugins",None)
    return result
assert normalize(before)==normalize(after),"unrelated or unexpected config delta"
print("NATIVE SELECTION / CONFIG SCOPE: PASS")
PYCODE
  local check_rc=$?
  test "$check_rc" -eq 0 || return "$check_rc"
  test "$(sha256sum "$FACTS" | cut -d' ' -f1)" = "$FACT_SHA" || { echo "BLOCKED: application dependency facts changed"; return 1; }
  { test ! -e "$I/publication.json" && test ! -L "$I/publication.json"; } || return 1
  cmp -s "$P/selected.json" "$A/pm-selected.before" || return 1
  guard_policy || return 1
  echo "DEPENDENCY FACTS / PM GENERATION UNCHANGED: PASS"
}
cleanup() {
  local rc=$?
  trap - EXIT
  if [ "$rc" -ne 0 ] && [ "$STOPPED" -eq 1 ]; then
    echo "=== NATIVE RECOVERY ==="
    if ! ctl stop hermes-gateway.service; then
      echo "BLOCKED: cannot ensure PRIME stopped"
      exit "$rc"
    fi
    if [ "$CREATED" -eq 1 ]; then
      if [ "$ATTEMPTED" -eq 0 ] || { cmp -s "$H/config.yaml" "$A/config.before" && test "$(sha256sum "$FACTS" | cut -d' ' -f1)" = "$FACT_SHA" && test ! -e "$I/publication.json" && test ! -L "$I/publication.json"; }; then
        # No selection committed: retain exact staged source outside discovery.
        test -d "$TARGET" && test ! -L "$TARGET" || exit "$rc"
        mv -T -- "$TARGET" "$A/disabled-plugin" || exit "$rc"
      else
        # No direct YAML restoration; require native inverse and verify full scope.
        if plan disable >>"$A/recovery.log" 2>&1 &&
           native disable >>"$A/recovery.log" 2>&1 &&
           state disable >>"$A/recovery.log" 2>&1; then
          echo "NATIVE DISABLE RECOVERY: PASS"
          # Keep disabled source and native disable marker for forensic evidence.
        else
          echo "BLOCKED: native recovery not established; PRIME remains stopped for review"
          echo "PROTECTED EVIDENCE: $A"
          exit "$rc"
        fi
      fi
    fi
    if guard_policy && test ! -e "$I/publication.json" && test ! -L "$I/publication.json" &&
       test "$(sha256sum "$FACTS" | cut -d' ' -f1)" = "$FACT_SHA"; then
      ctl start hermes-gateway.service && ctl is-active --quiet hermes-gateway.service &&
        echo "RECOVERY: PRIME running" || echo "RECOVERY: service start requires review"
    else
      echo "BLOCKED: policy, journal or dependency facts changed; restart withheld"
    fi
  fi
  runuser -u prime -- rm -rf -- "$S" || true
  echo "PROTECTED EVIDENCE: $A"
  exit "$rc"
}
trap cleanup EXIT
FACTS=$(unshare --net -- runuser -u prime -- env -i HOME=/home/prime HERMES_HOME="$H" PATH=/usr/bin:/bin \
 "$EXE" -I -B - "$R" <<'PYCODE'
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from pm.paths import runtime_facts_path
print(runtime_facts_path())
PYCODE
)
test -f "$FACTS" && test ! -L "$FACTS"
case "$FACTS" in "$H/"*) ;; *) echo "BLOCKED: facts outside PRIME home"; exit 1;; esac
cp -p "$FACTS" "$A/runtime-facts.before"
FACT_SHA=$(sha256sum "$A/runtime-facts.before" | cut -d' ' -f1)
cp -p "$P/selected.json" "$A/pm-selected.before"
runuser -u prime -- cp -- "$H/config.yaml" "$S/config.before"
cp -p "$H/config.yaml" "$A/config.before"
cmp -s "$A/config.before" "$D/config.yaml.before"
test ! -e "$I/publication.json" && test ! -L "$I/publication.json"
guard_policy
guard_idle
test "$(ctl show hermes-gateway.service -p MainPID --value)" = "$PID"
echo "=== PRIME-ONLY NATIVE MAINTENANCE ==="
STOPPED=1
ctl stop hermes-gateway.service
test "$(ctl show hermes-gateway.service -p MainPID --value)" = 0
guard_idle
guard_policy
cmp -s "$H/config.yaml" "$A/config.before"
test "$(sha256sum "$FACTS" | cut -d' ' -f1)" = "$FACT_SHA"
test ! -e "$TARGET" && test ! -L "$TARGET"
runuser -u prime -- mkdir -p "$H/plugins"
runuser -u prime -- mkdir -m 0700 "$TARGET"
CREATED=1
for F in __init__.py plugin.yaml; do
  runuser -u prime -- sh -c 'umask 077; set -C; cat > "$1"' _ "$TARGET/$F" < "$D/plugin/$F"
  cmp -s "$D/plugin/$F" "$TARGET/$F"
done
if [ ! -e "$H/ryz3n-telemetry" ]; then
  runuser -u prime -- mkdir -m 0700 "$H/ryz3n-telemetry"
fi
plan enable
ATTEMPTED=1
native enable >"$A/enable-1.log" 2>&1
state enable
echo "NATIVE ENABLE: PASS"
# Demonstrate inverse while gateway is stopped, then restore intended enabled state.
plan disable
native disable >"$A/disable.log" 2>&1
state disable
echo "NATIVE INVERSE DISABLE: PASS"
plan enable
native enable >"$A/enable-2.log" 2>&1
state enable
echo "NATIVE RE-ENABLE: PASS"
cp -p "$H/config.yaml" "$A/config.enabled"
guard_policy
ctl start hermes-gateway.service
sleep 5
ctl is-active --quiet hermes-gateway.service
ctl show hermes-gateway.service -p MainPID -p ActiveState -p SubState
state enable
echo "PRODUCTION NATIVE ENABLE / INVERSE / RE-ENABLE: PASS"
echo "PRIME SERVICE START: PASS"
echo "LIVE HOOK / TELEMETRY ACCEPTANCE: PENDING"
echo "AUTOWAKE: DISABLED"
STOPPED=0
