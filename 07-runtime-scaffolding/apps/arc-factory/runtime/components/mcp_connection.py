"""Factory candidate: build a native Hermes remote MCP entry from reviewed inputs.
No network calls, account grants, credentials, installs or runtime writes.
The trusted provisioner supplies a reviewed catalog entry, not arbitrary model input.
"""
import re
from urllib.parse import urlsplit


def prepare_remote_entry(reviewed, approved_tools):
    """Prepare a disabled, least-privilege OAuth entry for a single Owner profile.

    Endpoint and tool review, network egress policy, isolated profile, account
    consent, discovery and actual activation must be enforced by the caller.
    An HTTPS syntax check alone does not validate the destination.
    """
    if set(reviewed) != {"name", "url", "tools"}:
        raise ValueError("reviewed catalog entry required")
    name = reviewed["name"]
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name):
        raise ValueError("invalid connection name")
    url = reviewed["url"]
    if not isinstance(url, str) or any(c.isspace() for c in url):
        raise ValueError("invalid endpoint")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or parsed.port not in (None, 443)):
        raise ValueError("reviewed HTTPS endpoint required; no inline credentials")
    available = reviewed["tools"]
    if not isinstance(available, list) or not isinstance(approved_tools, list):
        raise ValueError("explicit tool lists required")
    for items in (available, approved_tools):
        if not items or any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", x) for x in items):
            raise ValueError("explicit non-wildcard tools required")
    if not set(approved_tools).issubset(available):
        raise ValueError("tool not in reviewed catalog")
    return name, {
        "url": url,
        "auth": "oauth",
        "enabled": False,
        "ssl_verify": True,
        "trust": "untrusted",
        "tools": {"include": sorted(set(approved_tools)), "resources": False, "prompts": False},
        "sampling": {"enabled": False},
        "elicitation": {"enabled": False},
        "events": False,
    }

def enable_native_hosted(config, platform):
    """Enable native connections only; preserve all unrelated grants.
    Local executable MCP remains disabled until reviewed. No account login here.
    """
    import copy
    result = copy.deepcopy(config)
    if result.get("mcp_servers"):
        raise ValueError("existing MCP servers require preservation review")
    platform_sets = result.get("platform_toolsets", {})
    chosen = platform_sets.get(platform)
    if not isinstance(chosen, list) or "no_mcp" not in chosen:
        raise ValueError("expected existing scoped no_mcp policy")
    if "connections" not in chosen:
        chosen.append("connections")
    if "toolsets" in result:
        if not isinstance(result["toolsets"], list):
            raise ValueError("unexpected toolsets")
        if "connections" not in result["toolsets"]:
            result["toolsets"].append("connections")
    disabled = result.get("agent", {}).get("disabled_toolsets")
    if not isinstance(disabled, list):
        raise ValueError("expected explicit deny list")
    result["agent"]["disabled_toolsets"] = [x for x in disabled if x != "connections"]
    return result


def self_test():
    original = {"mcp_servers": {}, "toolsets": ["todo"],
                "platform_toolsets": {"cli": ["todo", "no_mcp"]},
                "agent": {"disabled_toolsets": ["connections", "terminal", "file"]}}
    candidate = enable_native_hosted(original, "cli")
    assert candidate["toolsets"] == ["todo", "connections"]
    assert candidate["platform_toolsets"]["cli"] == ["todo", "no_mcp", "connections"]
    assert candidate["agent"]["disabled_toolsets"] == ["terminal", "file"]
    assert "connections" not in original["toolsets"]
    assert enable_native_hosted(candidate, "cli") == candidate
    print("PASS: native connector grant only; existing deny policy preserved")


def install_violet():
    """One reversible native config update. No custom authorization system."""
    import os
    import stat
    import subprocess
    import tempfile
    import time
    from pathlib import Path
    import yaml
    if os.geteuid() != 0:
        raise PermissionError("root required")
    service = "hermes-violet-gateway.service"
    root = Path("/var/lib/violet")
    owner = root / ".hermes/profiles/violet"
    founder = root / "founder-conversation"
    source = Path("/opt/violet/hermes-src")
    mod = source / "plugins/platforms/telegram/founder_conversation.py"
    drop = Path("/etc/systemd/system") / (service + ".d") / "zz-native-connectors.conf"
    catalog = Path("/opt/violet/reviewed-mcp-catalog")
    if drop.exists() or catalog.exists():
        raise RuntimeError("existing connector activation; no overwrite")
    def run(*args):
        subprocess.run(args, check=True)
    def ready():
        previous = None
        for _ in range(30):
            pid = subprocess.check_output(["systemctl","show",service,"-p","MainPID","--value"],text=True).strip()
            active = subprocess.run(["systemctl","is-active","--quiet",service]).returncode == 0
            if active and pid.isdecimal() and int(pid)>0 and pid == previous:
                return pid
            previous = pid if active else None
            time.sleep(2)
        raise RuntimeError("gateway not ready")
    pid = ready()
    live = dict(x.split(b"=",1) for x in Path("/proc",pid,"environ").read_bytes().split(b"\0") if b"=" in x)
    if live.get(b"TOOL_GATEWAY_USER_TOKEN"):
        raise RuntimeError("existing process-wide connector token; no change")
    if live.get(b"HERMES_HOME",b"").decode() != str(owner):
        raise RuntimeError("unexpected active Hermes home; no change")
    # Preserve existing inference auth. Stop for connector-related or unrecognized stores.
    for h in (owner, founder, root / ".hermes"):
        auth_path = h / "auth.json"
        if auth_path.is_symlink():
            raise RuntimeError("symlinked auth store needs review; no change")
        if auth_path.exists():
            import json
            try:
                state = json.loads(auth_path.read_text(encoding="utf-8-sig"))
                if not isinstance(state, dict) or "systems" in state:
                    raise ValueError("unknown or legacy auth schema")
                if not any(k in state for k in ("providers", "credential_pool")):
                    raise ValueError("unknown auth schema")
                for k in ("providers", "credential_pool"):
                    section = state.get(k, {})
                    if not isinstance(section, dict):
                        raise ValueError("unexpected auth section")
                    if any("nous" in str(name).casefold() or "connector" in str(name).casefold()
                           for name in section):
                        raise ValueError("existing connector-related identity")
                active = str(state.get("active_provider") or "").casefold()
                if "nous" in active or "connector" in active:
                    raise ValueError("existing connector-related active provider")
            except (OSError, ValueError, TypeError):
                raise RuntimeError("existing auth store may contain connector identity or unknown schema; no change") from None
            print("PASS: existing non-connector auth store preserved:", h.name)
        if (h / "shared").exists() and any((h / "shared").iterdir()):
            raise RuntimeError("existing shared auth state; no change")
        env = h / ".env"
        if env.is_file() and re.search(r"(?m)^\s*(?:export\s+)?(?:TOOL_GATEWAY_USER_TOKEN|NOUS_API_KEY|NOUS_ACCESS_TOKEN)\s*=",env.read_text()):
            raise RuntimeError("existing connector credential configuration; no change")
    if live.get(b"HERMES_SHARED_AUTH_DIR"):
        raise RuntimeError("existing shared auth override; no change")
    # Verify upstream root resolution without reading tokens or making network calls.
    probe = "from hermes_constants import get_default_hermes_root; print(get_default_hermes_root())"
    def get_root(home, hermes):
        return subprocess.check_output(["runuser","-u","violet","--","env","-i",
          "PATH=/usr/bin:/bin","HOME="+home,"HERMES_HOME="+str(hermes),
          "PYTHONPATH="+str(source),"/opt/violet/hermes/bin/python","-c",probe],text=True,cwd="/").strip()
    owner_root = get_root(live.get(b"HOME",str(root).encode()).decode(),owner)
    founder_root = get_root(str(founder),founder)
    if Path(owner_root).resolve()!= (root/".hermes").resolve() or Path(founder_root).resolve()!=founder.resolve():
        raise RuntimeError("native roots differ from reviewed layout; no change")
    files = {}
    for h, platform in ((owner,"telegram"),(founder,"cli")):
        p = h/"config.yaml"
        cfg = yaml.safe_load(p.read_bytes())
        files[p] = yaml.safe_dump(enable_native_hosted(cfg,platform),sort_keys=False).encode()
    src = mod.read_text()
    old = '"--oneshot","-Q","-t","todo,ryz3n_supervision"]'
    if src.count(old)!=1 or src.count('"PYTHONNOUSERSITE":"1"}')!=1:
        raise RuntimeError("Founder CLI anchor mismatch; no change")
    src = src.replace(old,'"--oneshot","-Q","-t","todo,ryz3n_supervision,connections"]',1)
    src = src.replace('"PYTHONNOUSERSITE":"1"}',
        '"PYTHONNOUSERSITE":"1","HERMES_SHARED_AUTH_DIR":str(HOME/"shared"),'
        '"HERMES_OPTIONAL_MCPS":'+repr(str(catalog))+'}',1)
    compile(src,str(mod),"exec")
    files[mod]=src.encode()
    originals={}
    for p in files:
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_mode&0o022:
            raise PermissionError("unexpected file metadata")
        originals[p]=(p.read_bytes(),s)
    backup=Path(tempfile.mkdtemp(prefix="native-connectors-",dir="/root/violet-recovery"))
    backup.chmod(0o700)
    for i,(p,(data,s)) in enumerate(originals.items()):
        (backup/str(i)).write_bytes(data)
    (backup/"paths.txt").write_text("\n".join(str(p) for p in originals))
    def atomic(p,data,s):
        fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=".connectors-")
        try:
            with os.fdopen(fd,"wb") as out:
                out.write(data);os.fchown(out.fileno(),s.st_uid,s.st_gid);os.fchmod(out.fileno(),stat.S_IMODE(s.st_mode))
            os.replace(tmp,p)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
    try:
        run("systemctl","stop",service)
        catalog.mkdir(mode=0o755)
        drop.write_text("[Service]\nEnvironment=HERMES_SHARED_AUTH_DIR="+str(owner/"shared")+"\nEnvironment=HERMES_OPTIONAL_MCPS="+str(catalog)+"\n")
        drop.chmod(0o644)
        for p,data in files.items(): atomic(p,data,originals[p][1])
        run("systemctl","daemon-reload")
        run("systemctl","start",service)
        ready()
    except BaseException:
        subprocess.run(["systemctl","stop",service],check=False)
        for p,(data,s) in originals.items(): atomic(p,data,s)
        drop.unlink(missing_ok=True)
        if catalog.exists(): catalog.rmdir()
        subprocess.run(["systemctl","daemon-reload"],check=False)
        subprocess.run(["systemctl","start",service],check=False)
        print("Previous configuration restored; verify gateway. Backup:",backup)
        raise
    print("PASS: native hosted connections enabled in both profile configurations")
    print("PASS: separate native auth roots; no existing account copied")
    print("PASS: active gateway; backup:",backup)
    print("Live tool visibility, separate provider identity, consent and actual execution still require validation.")
    print("Local executable MCP remains disabled; no account connected by installer.")


if __name__ == "__main__":
    import sys
    self_test()
    if sys.argv[1:] == ["--install-violet"]:
        install_violet()
