#!/usr/bin/env bash
# Read-only native dependency/publication planning, not an activation.
set -euo pipefail
umask 077
test "$(id -u)" = 0
cd /tmp
H=/home/prime/.hermes
R="$H/hermes-agent"
P="$H/installs/a98afbf556c9f9a8/pm-runtime"
GEN=ef20e75ed457423eab2aa4c39553a756
EXE="$P/generations/$GEN/bin/python"
B=/var/backups/ryz3n-telemetry-20261215T100503Z-t37yrn9y
NAME=ryz3n-cache-controller
G=$(id -gn prime)
test -x "$EXE"
test ! -e "$H/plugins/$NAME" && test ! -L "$H/plugins/$NAME"
D=$(python3 -B - "$B" <<'PY'
from pathlib import Path
import sys
matches=[p for p in Path(sys.argv[1]).glob("release-v0.1.10-*") if p.is_dir() and not p.is_symlink()]
assert len(matches)==1,"protected release ambiguous"
d=matches[0]
assert d.stat().st_uid==0 and not d.stat().st_mode & 0o077
print(d)
PY
)
test "$(git hash-object "$D/plugin/__init__.py")" = 23b564ecedb5c5b3d2fdf7ad46c2804c0762dc95
test "$(git hash-object "$D/plugin/plugin.yaml")" = 5c6d3f084cd14550f9b5a3148867ba98dd228e03
cmp -s "$H/config.yaml" "$D/config.yaml.before" || { echo "BLOCKED: live config drift"; exit 1; }
S=$(runuser -u prime -- mktemp -d /tmp/ryz3n-pm-plan-XXXXXX)
trap 'runuser -u prime -- rm -rf -- "$S"' EXIT
runuser -u prime -- mkdir "$S/$NAME"
for F in __init__.py plugin.yaml; do
  install -o prime -g "$G" -m 0600 "$D/plugin/$F" "$S/$NAME/$F"
done
timeout 90s unshare --mount --net --propagation private -- bash -c '
set -eu
mount --bind /home/prime /home/prime
mount -o remount,bind,ro /home/prime
exec runuser -u prime -- env -i HOME=/home/prime HERMES_HOME="$1" TMPDIR="$5" PATH=/usr/bin:/bin "$2" -I -B - "$3" "$4" "$5/ryz3n-cache-controller"
' _ "$H" "$EXE" "$R" "$P" "$S" <<'PY'
import sys,json,hashlib
from pathlib import Path
root, pmroot, stage=map(Path,sys.argv[1:])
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
need(home==Path("/home/prime/.hermes").resolve(),"wrong Hermes home")
need(paths.repo_root().resolve()==root.resolve(),"wrong Hermes checkout")
install=install_state_dir(root)
need((install/"pm-runtime").resolve()==pmroot.resolve(),"wrong managed install")
selected=json.loads((pmroot/"selected.json").read_text())
need(Path(sys.prefix).resolve()==(pmroot/selected["generation"]).resolve() and is_runtime(),"selected PM generation changed")
refuse_dependency_change()
need(not (install/"publication.json").exists() and not (install/"publication.json").is_symlink(),"unresolved native publication journal")
print("PM GENERATION / JOURNAL PRECONDITIONS: PASS")
homes=[Path(p).resolve() for p in dependency_homes()]
print("DEPENDENCY HOMES:",len(homes))
need(home in homes,"PRIME not in native dependency-home scope")
manifest=validate_manifest(stage)
name="ryz3n-cache-controller"
need(manifest.get("name")==name and str(manifest.get("version"))=="0.1.10","manifest mismatch")
print("NATIVE MANIFEST ADMISSION PRECHECK: PASS")
config=read_home_selection(home) or {}
plugins=config.get("plugins") or {}
enabled=set(plugins.get("enabled") or ())
disabled=set(plugins.get("disabled") or ())
need(name not in enabled,"target already selected")
baseline=candidate_members()
data={"home":str(home),"enabled":sorted(enabled|{name}),"disabled":sorted(disabled-{name}),
      "extra_dirs":[str(stage)],"settled":[name],
      "expected_config":hashlib.sha256((home/"config.yaml").read_bytes()).hexdigest()}
proposal=Selection(data)
change=PluginSelection(data)
# Exact workspace membership equality avoids treating a temporary member path
# as a prediction of the eventual installed member identity.
need(change.members==baseline,"observer changes native workspace membership; rebuild qualification required")
print("PROPOSED DEPENDENCY MEMBERSHIP UNCHANGED: PASS")
facts=Facts(paths.runtime_facts_path(),strict=True)
fact=facts.get("venv") or {}
need(isinstance(fact.get("extras"),list) and bool(fact.get("stamp")),"missing committed application dependency facts")
package=get_package("venv")
shipped,frozen=_feature_policy(None,repair=False)
need(frozen is None,"frozen feature policy requires review")
extras,carried,automatic=with_pre_pm_baseline(package,None,carried=None,automatic=[],plugins=proposal)
extras=_without_new_declines(package,extras,automatic)
_refuse_declined(package,extras,explicit=True)
features,stamp,inputs=_target_selection(package,fact,extras=extras,
    inputs={"plugin_dirs":change.members},repair=False,shipped=shipped,frozen=frozen)
need(_runtime_state_matches(fact,stamp),"native application dependency generation would need rebuilding")
print("CURRENT APPLICATION DEPENDENCY SELECTION MATCHES PROPOSAL: PASS")
print("READ-ONLY NO-REBUILD PLAN: PASS (prediction, not publication)")
PY
echo "=== NATIVE JOURNAL RECOVERY IMPLEMENTATION ==="
python3 -B - "$R/hermes_cli/runtime_state.py" <<'PY'
import ast,sys
from pathlib import Path
source=Path(sys.argv[1]).read_text()
functions={n.name:n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
for name in ("recover_publication","finish_publication"):
    assert name in functions,name
    print(ast.get_source_segment(source,functions[name]))
PY
echo "NO PRODUCTION CHANGE"
