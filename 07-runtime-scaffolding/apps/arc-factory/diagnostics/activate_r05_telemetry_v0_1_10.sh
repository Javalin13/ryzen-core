#!/usr/bin/env bash
# One-shot Founder-authorized PRIME-only maintenance procedure. Not a scheduler.
# Stop on any unexpected config, active execution, dependency or policy state.
set -euo pipefail
umask 077
test "$(id -u)" = 0

H=/home/prime/.hermes
R="$H/hermes-agent"
B=/var/backups/ryz3n-telemetry-20261215T100503Z-t37yrn9y
NAME=ryz3n-cache-controller
TARGET="$H/plugins/$NAME"
POLICY=/opt/ryz3n-prime-control/autowake-canary.json
PY="$H/tools/python-3.14.9+20261021-linux-x64/bin/python3.14"
PKG="$H/installs/a98afbf556c9f9a8/environments/35dacd25591449c2885299383baed187/venv/lib/python3.14/site-packages"
U=$(id -u prime)
G=$(id -gn prime)
ctl() {
  runuser -u prime -- env XDG_RUNTIME_DIR="/run/user/$U" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$U/bus" \
    systemctl --user "$@"
}
guard_policy() {
  test ! -e "$POLICY" && test ! -L "$POLICY" || {
    echo "BLOCKED: automatic wake policy present"; return 1;
  }
}
guard_idle() {
  python3 -B - "$H" <<'PYCODE'
import sqlite3, sys
from pathlib import Path
h = Path(sys.argv[1])
checks = [
    (h/"state.db", "session_admissions", "status",
     {"terminal", "completed", "failed", "cancelled", "canceled", "rejected", "aborted", "finished", "succeeded"}),
    (h/"state.db", "worker_executions", "status",
     {"terminal", "completed", "failed", "cancelled", "canceled", "rejected", "aborted", "finished", "succeeded"}),
    (h/"ryz3n-autobridge/master-claims.sqlite3", "wake_claims", "state", {"receipted"}),
]
for path, table, column, terminal in checks:
    if not path.is_file() or path.is_symlink():
        raise SystemExit("BLOCKED: database path changed")
    with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute(f"SELECT {column}, count(*) FROM {table} GROUP BY {column}").fetchall()
    if any(status not in terminal for status, count in rows):
        print(table, "status counts:", rows)
        raise SystemExit("BLOCKED: active or unrecognized execution state")
    print(table, "terminal-only check: PASS")
PYCODE
}

D=$(python3 -B - "$B" <<'PYCODE'
import sys
from pathlib import Path
p=Path(sys.argv[1])
matches=[d for d in p.glob("release-v0.1.10-*") if d.is_dir() and not d.is_symlink()]
if len(matches)!=1:
    raise SystemExit("BLOCKED: expected exactly one protected release directory")
d=matches[0]
if d.stat().st_uid!=0 or d.stat().st_mode & 0o077:
    raise SystemExit("BLOCKED: release directory not protected")
print(d)
PYCODE
)
echo "=== RELEASE AND MAINTENANCE PREFLIGHT ==="
(cd "$D"; sha256sum -c SHA256SUMS)
test "$(git hash-object "$D/plugin/__init__.py")" = 23b564ecedb5c5b3d2fdf7ad46c2804c0762dc95
test "$(git hash-object "$D/plugin/plugin.yaml")" = 5c6d3f084cd14550f9b5a3148867ba98dd228e03
test -f "$H/config.yaml" && test ! -L "$H/config.yaml"
cmp -s "$H/config.yaml" "$D/config.yaml.before" || { echo "BLOCKED: config changed since staging"; exit 1; }
test ! -e "$TARGET" && test ! -L "$TARGET"
test ! -L "$H/plugins"
if [ -e "$H/plugins" ]; then
  test -d "$H/plugins" && test "$(stat -c %u "$H/plugins")" = "$U"
fi
guard_policy
ctl is-active --quiet hermes-gateway.service
PID=$(ctl show hermes-gateway.service -p MainPID --value)
test "$PID" = 2193 || { echo "BLOCKED: gateway generation changed since qualification"; exit 1; }
test "$(stat -c %u "/proc/$PID")" = "$U"
test "$PY" -ef "/proc/$PID/exe"
test -f "$PKG/ruamel/yaml/__init__.py"
guard_idle

# Do not create or alter any production telemetry files before checking privacy.
python3 -B - "$H" "$U" <<'PYCODE'
import sys, stat
from pathlib import Path
h=Path(sys.argv[1]); uid=int(sys.argv[2])
for p, is_dir in [(h/"ryz3n-telemetry", True),
                  (h/"ryz3n-telemetry/cache-controller-shadow.jsonl", False)]:
    if not p.exists() and not p.is_symlink():
        continue
    s=p.lstat()
    if (s.st_uid!=uid or s.st_mode & 0o077 or
        not (stat.S_ISDIR(s.st_mode) if is_dir else stat.S_ISREG(s.st_mode))):
        raise SystemExit("BLOCKED: existing telemetry path requires preservation review")
print("Telemetry path privacy: PASS")
PYCODE

A=$(mktemp -d "$D/activation-XXXXXX")
S=$(runuser -u prime -- mktemp -d /tmp/ryz3n-native-enable-XXXXXX)
STOPPED=0
PLUGIN_CREATED=0
CONFIG_ATTEMPT=0
replace_config() {
  local new="$1" tmp
  tmp=$(mktemp "$H/.config-r05-XXXXXX")
  cp --preserve=mode,ownership -- "$H/config.yaml" "$tmp"
  cat "$new" > "$tmp"
  mv -T -- "$tmp" "$H/config.yaml"
}
cleanup() {
  local rc=$?
  trap - EXIT
  if [ "$rc" -ne 0 ] && [ "$STOPPED" -eq 1 ]; then
    echo "=== GUARDED ROLLBACK ==="
    if ! ctl stop hermes-gateway.service; then
      echo "BLOCKED: could not stop PRIME for rollback; no config restoration attempted"
      exit "$rc"
    fi
    if [ "$CONFIG_ATTEMPT" -eq 1 ]; then
      if cmp -s "$H/config.yaml" "$A/config.yaml.after"; then
        replace_config "$D/config.yaml.before" || exit "$rc"
      elif ! cmp -s "$H/config.yaml" "$D/config.yaml.before"; then
        echo "BLOCKED: unexpected config drift; no overwrite"
        exit "$rc"
      fi
    fi
    if [ "$PLUGIN_CREATED" -eq 1 ]; then
      if [ -d "$TARGET" ] && [ ! -L "$TARGET" ]; then
        mv -T -- "$TARGET" "$A/rollback-plugin" || exit "$rc"
      else
        echo "BLOCKED: plugin target changed; manual review required"
        exit "$rc"
      fi
    fi
    if guard_policy; then
      ctl start hermes-gateway.service && ctl is-active --quiet hermes-gateway.service \
        && echo "ROLLBACK: PRIME running" || echo "ROLLBACK: PRIME start requires review"
    else
      echo "ROLLBACK: automatic policy changed; restart withheld"
    fi
  fi
  runuser -u prime -- rm -rf -- "$S" || true
  echo "PROTECTED ACTIVATION EVIDENCE: $A"
  exit "$rc"
}
trap cleanup EXIT

echo "=== NATIVE ENABLE IN ISOLATED SCRATCH ==="
runuser -u prime -- mkdir -p "$S/home/.hermes/plugins/$NAME"
install -o prime -g "$G" -m 0600 "$D/config.yaml.before" "$S/home/.hermes/config.yaml"
for F in __init__.py plugin.yaml; do
  install -o prime -g "$G" -m 0600 "$D/plugin/$F" "$S/home/.hermes/plugins/$NAME/$F"
done
# Read-only bind of the real PRIME home in a private mount namespace; no network.
# The native enable handler works on the disposable config; the live home is read-only.
cd "$S"
timeout 120s unshare --mount --net --propagation private -- bash -c '
set -eu
mount --bind /home/prime /home/prime
mount -o remount,bind,ro /home/prime
exec runuser -u prime -- env -i HOME="$1/home" HERMES_HOME="$1/home/.hermes" TMPDIR="$1" PATH=/usr/bin:/bin "$2" -I -B - "$3" "$4"
' _ "$S" "$PY" "$R" "$PKG" >"$A/native-enable.log" 2>&1 <<'PYCODE'
import sys
import inspect
from pathlib import Path
sys.path[:0] = [sys.argv[1], sys.argv[2]]
from hermes_cli.plugins_cmd import cmd_enable

# The installed CLI dispatch table delegates enable to exactly this handler.
# Use its native function, not the top-level managed-runtime bootstrap.
expected = Path(sys.argv[1]) / "hermes_cli/plugins_cmd.py"
actual = Path(inspect.getsourcefile(cmd_enable) or "")
if actual.resolve() != expected.resolve():
    raise SystemExit("BLOCKED: native enable handler source mismatch")
inspect.signature(cmd_enable).bind("ryz3n-cache-controller", allow_tool_override=False)
result = cmd_enable("ryz3n-cache-controller", allow_tool_override=False)
if result is not None and (isinstance(result, bool) or not isinstance(result, int) or result != 0):
    raise SystemExit("BLOCKED: unexpected native enable result")

PYCODE
echo "NATIVE ENABLE COMMAND: PASS"

# Validate the actual generated YAML: permit only target-specific enable/disable
# selection and an explicit denial of tool override. Reject unrelated changes.
unshare --net -- runuser -u prime -- env -i HOME="$S/home" HERMES_HOME="$S/home/.hermes" \
  PATH=/usr/bin:/bin "$PY" -I -B - "$PKG" "$H/config.yaml" "$S/home/.hermes/config.yaml" <<'PYCODE'
import sys
from copy import deepcopy
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from ruamel.yaml import YAML
yaml=YAML(typ="safe")
old=yaml.load(Path(sys.argv[2])) or {}
new=yaml.load(Path(sys.argv[3])) or {}
name="ryz3n-cache-controller"
def refuse(msg): raise SystemExit("BLOCKED: "+msg)
if not isinstance(old,dict) or not isinstance(new,dict): refuse("invalid YAML root")
o=deepcopy(old); n=deepcopy(new)
op=o.pop("plugins",{}) or {}; np=n.pop("plugins",{}) or {}
if o!=n or not isinstance(op,dict) or not isinstance(np,dict):
    refuse("unrelated config change")
enabled=False
for key in ("enabled","disabled"):
    before=op.pop(key,[]) or []; after=np.pop(key,[]) or []
    if not isinstance(before,list) or not isinstance(after,list):
        refuse("unexpected plugin selection shape")
    if [x for x in before if x!=name] != [x for x in after if x!=name]:
        refuse("other plugin selections changed")
    if key=="enabled":
        if after.count(name)>1: refuse("duplicate selection")
        enabled=name in after
    elif name in after:
        refuse("target still disabled")
oe=op.pop("entries",{}) or {}; ne=np.pop("entries",{}) or {}
if not isinstance(oe,dict) or not isinstance(ne,dict): refuse("unexpected entries shape")
ot=oe.pop(name,{}) or {}; nt=ne.pop(name,{}) or {}
if oe!=ne or op!=np or not isinstance(ot,dict) or not isinstance(nt,dict):
    refuse("unrelated plugin configuration change")
for key in set(ot)|set(nt):
    if ot.get(key)==nt.get(key): continue
    if key=="enabled" and nt.get(key) is True: continue
    if key in ("allow_tool_override","allow_tool_overrides") and nt.get(key) is False: continue
    refuse("unexpected target-specific setting change")
if nt.get("enabled") is False: refuse("target explicitly disabled")
if any(nt.get(k) is True for k in ("allow_tool_override","allow_tool_overrides")):
    refuse("tool override enabled")
if not (enabled or nt.get("enabled") is True): refuse("explicit enable not established")
print("NATIVE CONFIG DELTA: PASS (target only; no new tool override)")
PYCODE
runuser -u prime -- cat "$S/home/.hermes/config.yaml" > "$A/config.yaml.after"
cmp -s "$H/config.yaml" "$D/config.yaml.before" || { echo "BLOCKED: live config drift"; exit 1; }
(cd "$A"; sha256sum config.yaml.after > SHA256SUMS; sha256sum -c SHA256SUMS)

if [ "${1:-}" = "--prepare-only" ]; then
  echo "NATIVE ENABLE PREPARATION: PASS"
  echo "PRODUCTION UNCHANGED"
  exit 0
fi
test "$#" -eq 0 || { echo "BLOCKED: unknown argument"; exit 1; }

echo "=== PRIME-ONLY CONTROLLED STOP / INSTALL / START ==="
guard_policy
guard_idle
test "$(ctl show hermes-gateway.service -p MainPID --value)" = "$PID"
STOPPED=1
ctl stop hermes-gateway.service
test "$(ctl show hermes-gateway.service -p MainPID --value)" = 0
cmp -s "$H/config.yaml" "$D/config.yaml.before"
guard_policy
test ! -e "$TARGET" && test ! -L "$TARGET"
if [ ! -d "$H/plugins" ]; then
  install -d -o prime -g "$G" -m 0700 "$H/plugins"
fi
mkdir "$TARGET"
PLUGIN_CREATED=1
chown prime:"$G" "$TARGET"
chmod 0700 "$TARGET"
for F in __init__.py plugin.yaml; do
  install -o prime -g "$G" -m 0600 "$D/plugin/$F" "$TARGET/$F"
  cmp -s "$D/plugin/$F" "$TARGET/$F"
done
if [ ! -e "$H/ryz3n-telemetry" ]; then
  install -d -o prime -g "$G" -m 0700 "$H/ryz3n-telemetry"
fi
CONFIG_ATTEMPT=1
replace_config "$A/config.yaml.after"
cmp -s "$H/config.yaml" "$A/config.yaml.after"
guard_policy
ctl start hermes-gateway.service
sleep 3
ctl is-active --quiet hermes-gateway.service
ctl show hermes-gateway.service -p MainPID -p ActiveState -p SubState
guard_policy
echo "PRODUCTION INSTALLATION: PASS"
echo "PRIME SERVICE START: PASS"
echo "AUTOWAKE: DISABLED"
echo "LIVE HOOK/TELEMETRY ACCEPTANCE: PENDING ORDINARY AUTHORIZED TRAFFIC"
STOPPED=0
