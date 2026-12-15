#!/usr/bin/env bash
# Read-only, network-isolated probe of the existing PRIME native PM selection.
# No runtime preparation, dependency sync, configuration write, or service control.
set -euo pipefail
test "$(id -u)" = 0
cd /tmp
H=/home/prime/.hermes
R="$H/hermes-agent"
P="$H/installs/a98afbf556c9f9a8/pm-runtime"
PY="$H/tools/python-3.14.9+20261021-linux-x64/bin/python3.14"
PKG="$H/installs/a98afbf556c9f9a8/environments/35dacd25591449c2885299383baed187/venv/lib/python3.14/site-packages"
timeout 90s unshare --mount --net --propagation private -- bash -c '
set -eu
mount --bind /home/prime /home/prime
mount -o remount,bind,ro /home/prime
exec runuser -u prime -- env -i HOME=/home/prime HERMES_HOME="$1" PATH=/usr/bin:/bin "$2" -I -B - "$3" "$4" "$5"
' _ "$H" "$PY" "$R" "$PKG" "$P" <<'PYCODE'
import sys, json, os, subprocess
from pathlib import Path
root, pkg, pmroot = map(Path, sys.argv[1:])
sys.path[:0] = [str(root), str(pkg)]
from pm.runtime import _inputs, _python
from pm.environments import install_state_dir
from pm.paths import repo_root
from pm._uv import _toolchain
def need(test, message):
    if not test:
        raise SystemExit("BLOCKED: " + message)
need(repo_root().resolve() == root.resolve(), "repository resolution mismatch")
need((install_state_dir(root)/"pm-runtime").resolve()==pmroot.resolve(), "PM state path mismatch")
selection=json.loads((pmroot/"selected.json").read_text())
relative=Path(selection["generation"])
need(len(relative.parts)==2 and relative.parts[0]=="generations" and not relative.is_absolute() and ".." not in relative.parts,"unexpected selected generation path")
generation=pmroot/relative
need(generation.is_dir() and not generation.is_symlink() and generation.resolve().is_relative_to(pmroot.resolve()), "invalid generation")
marker=json.loads((generation/"pm-runtime.json").read_text())
need(marker.get("inputs")==selection.get("inputs") and bool(marker.get("inputs")), "marker and selection disagree")
print("SELECTED GENERATION:", relative.name)
print("SELECTION / MARKER: PASS")
tools=_toolchain(realize=False)
need(tools is not None, "existing pinned toolchain not resolved")
uv, python=tools
need(Path(uv).is_file() and Path(python).is_file(),"pinned toolchain missing")
need(selection["inputs"] in {_inputs(root/"pm",Path(python)),_inputs(root/"pm",Path(python),as_spelled=True)}, "selected generation does not match current native PM lock and toolchain")
print("NATIVE INPUT IDENTITY: PASS")
exe=_python(generation)
need(exe.is_file(),"selected PM interpreter absent")
probe = '''
import sys
from pathlib import Path
import packaging, tomli_w, truststore
from ruamel.yaml import YAML
assert Path(sys.prefix).resolve()==Path(sys.argv[2]).resolve(), "PM generation prefix mismatch"
sys.path.insert(0,sys.argv[1])
from pm.runtime import is_runtime
assert is_runtime(), "native PM recognition failed"
print("SELECTED PM IMPORTS / RUNTIME RECOGNITION: PASS")
'''
subprocess.run([str(exe),"-I","-B","-c",probe,str(root),str(generation)],check=True,timeout=30)
from pm.packages import uv_cache_path
cache=uv_cache_path()
print("NATIVE CACHE PATH:", cache)
print("CACHE DIRECTORY EXISTS:",cache.is_dir())
print("READ-ONLY NATIVE PM QUALIFICATION: PASS")
PYCODE
echo "=== NATIVE PUBLICATION / RECOVERY ENTRY POINTS ==="
grep -nE '^def .*([Pp]ublish|rollback|recover|commit|sync_venv|generation|selection)' "$R/pm/publication.py" "$R/pm/install.py" || true
echo "NO PRODUCTION CHANGE"
