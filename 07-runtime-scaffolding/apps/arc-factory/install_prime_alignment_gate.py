#!/usr/bin/env python3
"""Temporary PRIME-only native material-dispatch freshness restriction.
Preserves native tool scopes/approvals. No new authority or credentials.
A changed TO, FROM or reviewed source blocks affected tool dispatch until a new
independently reviewed snapshot is installed. No automatic snapshot promotion.
Not a security boundary against a compromised Unix account or a universal
guard for direct subprocesses, in-flight operations or non-Hermes paths.
"""
import os,stat,subprocess,tempfile,pwd,sys,json
from pathlib import Path
ROOT=Path("/opt/ryz3n-prime-control")
SOURCE=Path("/home/prime/.hermes/hermes-agent/agent/tool_executor.py")
OLD_SHA="bcc8a4b1906739f0a2903a960c886e2171cb5dfe"
ANCHOR="    guardrail_decision = None\n    if block_body is None:\n        guardrail_decision = agent._tool_guardrails.before_call(ref.name, ref.args)"
PATCH="    # RYZ3N: additional freshness restriction. Native policy is never bypassed.\n    # Ordinary local read-only file tools retain their existing policy.\n    if block_body is None and ref.name not in (\"read_file\", \"search_files\"):\n        try:\n            import subprocess as _ryz_subprocess\n            _fresh = _ryz_subprocess.run(\n                [\"/usr/bin/python3\", \"-I\", \"/opt/ryz3n-prime-control/dispatch_freshness.py\"],\n                stdin=_ryz_subprocess.DEVNULL, stdout=_ryz_subprocess.DEVNULL,\n                stderr=_ryz_subprocess.DEVNULL, timeout=100, check=False)\n            _aligned = _fresh.returncode == 0\n        except Exception:\n            _aligned = False\n        if not _aligned:\n            block_body = {\"error\": \"RYZ3N material tool dispatch blocked: current bridge/source is unreviewed or unavailable. Use existing Consume and LUX review; do not retry through another tool.\"}\n            block_error_type = \"ryz3n_alignment_block\"\n\n    guardrail_decision = None\n    if block_body is None:\n        guardrail_decision = agent._tool_guardrails.before_call(ref.name, ref.args)"
GUARD="\"\"\"Model-independent freshness gate for the existing RYZ3N Mission Controller.\n\nThis module is a read-only pre-action check, not an authority grant or dispatcher.\nThe caller must supply a trusted, independently reviewed mission scope and pinned\nsource; never derive the approval from model text or an unreviewed bridge message.\nNo owner data, tool execution, Git write, checkout reset or privilege change.\n\"\"\"\nfrom dataclasses import dataclass\nimport hashlib\nimport re\nimport subprocess\nfrom pathlib import PurePosixPath\nfrom urllib.parse import urlsplit\n\nHEX = re.compile(r\"[0-9a-f]{40}\")\nBRIDGE_PATHS = (\"TO_PRIME.md\", \"FROM_PRIME.md\")\n\n\n@dataclass(frozen=True)\nclass Snapshot:\n    head: str\n    blobs: tuple[tuple[str, str], ...]\n\n\n@dataclass(frozen=True)\nclass Decision:\n    allowed: bool\n    reason: str\n\n\ndef _valid_path(path):\n    p = PurePosixPath(path)\n    return bool(path and not p.is_absolute() and \"..\" not in p.parts\n                and \":\" not in path and \"\\\\\" not in path\n                and not any(ord(c) < 32 for c in path))\n\n\ndef _valid_snapshot(snapshot):\n    if not HEX.fullmatch(snapshot.head):\n        return False\n    paths = [p for p, _ in snapshot.blobs]\n    return (len(paths) == len(set(paths))\n            and set(BRIDGE_PATHS) <= set(paths)\n            and all(_valid_path(p) and HEX.fullmatch(b)\n                    for p, b in snapshot.blobs))\n\n\ndef _approved_remote(url):\n    if url.startswith(\"git@github.com:\"):\n        return url.split(\":\", 1)[1].lower().removesuffix(\".git\") == \"javalin13/ryzen-core\"\n    u = urlsplit(url)\n    return (u.scheme == \"https\" and u.hostname == \"github.com\"\n            and u.path.lower().removesuffix(\".git\") == \"/javalin13/ryzen-core\"\n            and not u.query and not u.fragment)\n\n\ndef _git(repo, *args):\n    import os\n    result = subprocess.run(\n        [\"git\", \"-C\", str(repo), *args], stdout=subprocess.PIPE,\n        stderr=subprocess.PIPE, timeout=30, check=True,\n        env={**os.environ, \"GIT_TERMINAL_PROMPT\": \"0\"},\n    )\n    return result.stdout\n\n\ndef _head(repo):\n    parts = _git(repo, \"ls-remote\", \"--exit-code\", \"origin\", \"refs/heads/main\").decode().split()\n    if len(parts) != 2 or parts[1] != \"refs/heads/main\" or not HEX.fullmatch(parts[0]):\n        raise RuntimeError(\"invalid authoritative remote\")\n    return parts[0]\n\n\ndef capture(repo, paths=BRIDGE_PATHS):\n    \"\"\"Fetch current canonical main, hash actual bytes, verify stable remote head.\"\"\"\n    paths = tuple(paths)\n    if len(paths) != len(set(paths)) or not set(BRIDGE_PATHS) <= set(paths):\n        raise ValueError(\"bridge paths required\")\n    if not all(_valid_path(p) for p in paths):\n        raise ValueError(\"invalid source path\")\n    url = _git(repo, \"remote\", \"get-url\", \"origin\").decode().strip()\n    if not _approved_remote(url):\n        raise RuntimeError(\"unexpected source remote\")\n    _git(repo, \"fetch\", \"--no-tags\", \"origin\", \"refs/heads/main\")\n    head = _git(repo, \"rev-parse\", \"FETCH_HEAD\").decode().strip()\n    if not HEX.fullmatch(head) or head != _head(repo):\n        raise RuntimeError(\"remote changed during capture\")\n    entries = []\n    for path in sorted(paths):\n        raw = _git(repo, \"show\", head + \":\" + path)\n        blob = hashlib.sha1(b\"blob \" + str(len(raw)).encode() + b\"\\0\" + raw).hexdigest()\n        if blob != _git(repo, \"rev-parse\", head + \":\" + path).decode().strip():\n            raise RuntimeError(\"source blob mismatch\")\n        entries.append((path, blob))\n    if head != _head(repo):\n        raise RuntimeError(\"remote advanced during source verification\")\n    return Snapshot(head, tuple(entries))\n\n\ndef evaluate(reviewed, current, *, operation, approved_operations, ancestry_verified):\n    \"\"\"Pure fail-closed decision. The trusted controller supplies bounded authority.\n\n    Unrelated main commits do not invalidate identical reviewed source. A changed\n    directive, receipt, required implementation blob or unknown lineage does.\n    A fresh snapshot cannot confer authorization for an unapproved operation.\n    \"\"\"\n    if not _valid_snapshot(reviewed) or not _valid_snapshot(current):\n        return Decision(False, \"invalid source evidence\")\n    if not operation or operation not in approved_operations:\n        return Decision(False, \"operation outside reviewed mission scope\")\n    if ancestry_verified is not True:\n        return Decision(False, \"source lineage not verified\")\n    before, after = dict(reviewed.blobs), dict(current.blobs)\n    if before.keys() != after.keys():\n        return Decision(False, \"reviewed source set changed\")\n    changed = [p for p in sorted(before) if before[p] != after[p]]\n    if changed:\n        return Decision(False, \"reviewed source advanced: \" + \", \".join(changed))\n    return Decision(True, \"reviewed operation and source freshness matched\")\n\n\ndef before_action(repo, reviewed, *, operation, approved_operations):\n    \"\"\"Call immediately before an already authorized, bounded material operation.\n\n    Never use a true decision as permission to run arbitrary commands. Existing\n    tool policy, approvals and isolation still apply. In-flight external effects\n    cannot be rolled back by this gate; re-check between bounded effects.\n    \"\"\"\n    try:\n        if not _valid_snapshot(reviewed):\n            return Decision(False, \"invalid reviewed source\")\n        current = capture(repo, tuple(p for p, _ in reviewed.blobs))\n        _git(repo, \"merge-base\", \"--is-ancestor\", reviewed.head, current.head)\n        if current.head != _head(repo):\n            return Decision(False, \"remote advanced before action\")\n        return evaluate(reviewed, current, operation=operation,\n                        approved_operations=approved_operations, ancestry_verified=True)\n    except Exception:\n        return Decision(False, \"fresh authoritative source unavailable\")\n\n\ndef selftest():\n    from unittest.mock import patch\n    a, b, c, d = (ch * 40 for ch in \"abcd\")\n    baseline = Snapshot(a, ((\"TO_PRIME.md\", b), (\"FROM_PRIME.md\", c), (\"reviewed.py\", d)))\n    def check(s, op=\"bounded\", lineage=True):\n        return evaluate(baseline, s, operation=op, approved_operations=(\"bounded\",), ancestry_verified=lineage)\n    assert check(baseline).allowed\n    assert check(Snapshot(d, baseline.blobs)).allowed\n    for target in (\"TO_PRIME.md\", \"FROM_PRIME.md\", \"reviewed.py\"):\n        changed = Snapshot(d, tuple((p, a if p == target else v) for p, v in baseline.blobs))\n        assert not check(changed).allowed\n    assert not check(baseline, \"unreviewed\").allowed\n    assert not check(baseline, lineage=False).allowed\n    assert not check(Snapshot(a, ((\"TO_PRIME.md\", b),))).allowed\n    with patch(__name__ + \".capture\", side_effect=TimeoutError):\n        assert not before_action(\".\", baseline, operation=\"bounded\", approved_operations=(\"bounded\",)).allowed\n    with patch(__name__ + \".capture\", return_value=baseline), patch(__name__ + \"._git\", return_value=b\"\"), patch(__name__ + \"._head\", return_value=d):\n        assert not before_action(\".\", baseline, operation=\"bounded\", approved_operations=(\"bounded\",)).allowed\n    print(\"PASS: alignment gate — 10 checks; no network or external actions\")\n\n\nif __name__ == \"__main__\":\n    import sys\n    if sys.argv[1:] != [\"--selftest\"]:\n        raise SystemExit(\"Use --selftest; live invocation is through the trusted Mission Controller.\")\n    selftest()\n"
CHECKER="\"\"\"Additional dispatch freshness restriction only; no tool authorization.\"\"\"\nimport sys\nfrom pathlib import Path\nsys.path.insert(0,str(Path(__file__).resolve().parent))\nfrom master_alignment_guard import Snapshot, before_action\nREVIEWED=Snapshot(\"bdb8f361fe1dd2597b73f3370f75331a601875ce\",tuple(tuple(x) for x in [[\"TO_PRIME.md\",\"16ee54fc9fc67f13bc8379ad031f93e6f7e30fc0\"],[\"FROM_PRIME.md\",\"e771f756d701f60db2a42d3db9521187b861f79b\"],[\"07-runtime-scaffolding/apps/arc-factory/master_alignment_guard.py\",\"3d37d4e19680c35517ec7c45fc8d116b7a709915\"],[\"07-runtime-scaffolding/apps/arc-factory/install_prime_consume_ingress.py\",\"08e92446ae36cfc2ff34f4f0a87010e6daf54e01\"]]))\ndef main():\n    result=before_action(\"/home/prime/repos/ryzen-core\",REVIEWED,operation=\"native-dispatch-freshness-check\",approved_operations=(\"native-dispatch-freshness-check\",))\n    print(\"MATCH\" if result.allowed else \"BLOCKED\")\n    return 0 if result.allowed else 1\nif __name__==\"__main__\":sys.exit(main())\n"
def run(*a,**kw):return subprocess.run(a,check=True,**kw)
def safe(p,directory=False):
    st=p.lstat()
    if not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)) or st.st_uid!=0 or st.st_mode&0o022:
        raise PermissionError("unexpected control source permissions")
def atomic(p,data):
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=".alignment-")
    try:
        with os.fdopen(fd,"wb") as f:f.write(data);os.fchmod(f.fileno(),0o644);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
PATCHER="""import os,sys,stat,hashlib,json,tempfile
from pathlib import Path
p=Path(sys.argv[1]);sha,anchor,patch,mode=json.loads(sys.stdin.read())
st=p.lstat()
if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid():raise SystemExit('BLOCKED: unexpected native source identity')
raw=p.read_bytes()
def blob(x):return hashlib.sha1(b'blob '+str(len(x)).encode()+b'\\0'+x).hexdigest()
old=raw.decode()
if mode=='install':
    if blob(raw)!=sha or old.count(anchor)!=1:raise SystemExit('BLOCKED: source differs from reviewed revision')
    new=old.replace(anchor,patch)
elif mode=='rollback':
    if old.count(patch)!=1 or blob(old.replace(patch,anchor).encode())!=sha:raise SystemExit('BLOCKED: source changed, review before rollback')
    new=old.replace(patch,anchor)
else:raise SystemExit(2)
compile(new,str(p),'exec')
fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.dispatch-alignment-')
try:
    with os.fdopen(fd,'wb') as f:f.write(new.encode());os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.flush();os.fsync(f.fileno())
    os.replace(tmp,p)
finally:
    if os.path.exists(tmp):os.unlink(tmp)
print('Native dispatch source:',mode)
"""
def patch(mode):
    run("runuser","-u","prime","--","/usr/bin/python3","-I","-c",PATCHER,str(SOURCE),input=json.dumps([OLD_SHA,ANCHOR,PATCH,mode]),text=True)
def unit(*args):
    uid=pwd.getpwnam("prime").pw_uid
    run("runuser","-u","prime","--","env",f"XDG_RUNTIME_DIR=/run/user/{uid}",f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus","systemctl","--user",*args,"hermes-gateway.service")
def main():
    if os.geteuid()!=0:raise PermissionError("operator root required")
    if sys.argv[1:] == ["rollback"]:
        patch("rollback");unit("restart");unit("is-active");return
    if sys.argv[1:] != ["install"]:raise SystemExit("Pass install or rollback.")
    for p in (ROOT,*ROOT.parents):safe(p,True)
    # Exact pinned source; never replace an existing conflicting reviewed file.
    for name,value in (("master_alignment_guard.py",GUARD),("dispatch_freshness.py",CHECKER)):
        p=ROOT/name;compile(value,str(p),"exec")
        if p.exists() or p.is_symlink():
            safe(p)
            if p.read_bytes()!=value.encode():raise SystemExit("BLOCKED: conflicting control source")
        else:atomic(p,value.encode())
    run("runuser","-u","prime","--","/usr/bin/python3","-I",str(ROOT/"master_alignment_guard.py"),"--selftest",timeout=30)
    run("runuser","-u","prime","--","/usr/bin/python3","-I",str(ROOT/"dispatch_freshness.py"),timeout=100)
    unit("is-active")
    patch("install")
    try:unit("restart");unit("is-active")
    except BaseException:patch("rollback");unit("restart");raise
    print("PRIME material dispatch freshness gate installed; VIOLET untouched.")
    print("Review required after changed TO/FROM or source. Existing consume route retained.")
if __name__=="__main__":main()
