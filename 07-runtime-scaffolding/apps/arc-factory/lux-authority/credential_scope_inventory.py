"""Known PRIME Git credential-source inventory; metadata only, never secrets.

Run as PRIME, not root. Does not authenticate, read token values into output,
change config, revoke credentials, or assert exhaustive scope isolation.
"""
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
from urllib.parse import urlsplit

CORE="/home/prime/repos/ryzen-core"
ENV_KEYS=("GH_TOKEN","GITHUB_TOKEN","GITHUB_PAT","GH_ENTERPRISE_TOKEN","GIT_ASKPASS",
          "SSH_ASKPASS","SSH_AUTH_SOCK","GIT_CONFIG","GIT_CONFIG_GLOBAL",
          "GIT_CONFIG_SYSTEM","GIT_CONFIG_COUNT","GIT_CONFIG_PARAMETERS",
          "GIT_SSH","GIT_SSH_COMMAND","GH_CONFIG_DIR","XDG_CONFIG_HOME")

def file_present(path):
    return os.path.lexists(path)

def classify_helper(value):
    v=value.strip()
    if not v:return "RESET"
    if re.fullmatch(r"store",v):return "STORE_DEFAULT"
    if v.startswith("store "):return "STORE_CUSTOM"
    if "gh auth git-credential" in v:return "GH"
    if v.startswith("cache"):return "CACHE"
    if v.startswith("manager"):return "MANAGER"
    return "CUSTOM"

def inspect(env):
    home=Path(env.get("HOME") or pwd.getpwuid(os.geteuid()).pw_dir)
    xdg=Path(env.get("XDG_CONFIG_HOME") or home/".config")
    gh=Path(env.get("GH_CONFIG_DIR") or xdg/"gh")
    report={"env_present":[k for k in ENV_KEYS if k in env],
            "files":{label:file_present(path) for label,path in {
                "git_credentials":home/".git-credentials",
                "xdg_git_credentials":xdg/"git/credentials",
                "gh_hosts":gh/"hosts.yml","netrc":home/".netrc",
                "ssh_directory":home/".ssh"}.items()}}
    result=subprocess.run(["/usr/bin/git","-C",CORE,"config","--null","--list"],
                          env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          stdin=subprocess.DEVNULL,timeout=10)
    if result.returncode:
        report["config"]="INCONCLUSIVE"
        return report
    helpers=[]; extra=0; rewrite=0; askpass=0
    for record in result.stdout.decode("utf-8","replace").split("\0"):
        key,_,value=record.partition("\n")
        key=key.lower()
        if key.startswith("credential.") and key.endswith(".helper"):
            helpers.append(classify_helper(value))
        if key.startswith("http.") and key.endswith(".extraheader"):extra+=1
        if key.startswith("url.") and key.endswith((".insteadof",".pushinsteadof")):rewrite+=1
        if key=="core.askpass":askpass+=1
    report.update(helpers=helpers,extraheader_count=extra,url_rewrite_count=rewrite,askpass_count=askpass)
    p=home/".git-credentials"
    if p.is_file():
        try:
            if p.stat().st_size>65536:raise ValueError()
            entries=[urlsplit(line.strip()) for line in p.read_text().splitlines() if line.strip()]
            github=[e for e in entries if e.hostname=="github.com"]
            report["github_store_entries"]=len(github)
            report["fine_grained_prefix_entries"]=sum((e.password or "").startswith("github_pat_") for e in github)
        except (OSError,ValueError,UnicodeError):
            report["github_store_entries"]="INCONCLUSIVE"
    return report

def main():
    if os.geteuid()!=1001:raise SystemExit("REFUSED: expected PRIME UID")
    env=dict(os.environ)
    env.update(XDG_RUNTIME_DIR="/run/user/1001",DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1001/bus")
    r=subprocess.run(["/usr/bin/systemctl","--user","show","hermes-gateway.service","-p","MainPID","--value"],
                     env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,check=True)
    pid=r.stdout.decode().strip()
    if not re.fullmatch(r"[1-9][0-9]*",pid):raise SystemExit("REFUSED: invalid gateway PID")
    with open("/proc/"+pid+"/environ","rb") as f:raw=f.read(2000001)
    if len(raw)>2000000:raise SystemExit("REFUSED: oversized environment")
    gateway={os.fsdecode(k):os.fsdecode(v) for part in raw.split(b"\0") if b"=" in part for k,v in [part.split(b"=",1)]}
    if not gateway:raise SystemExit("REFUSED: empty gateway environment")
    for route,source in (("CLEAN",env),("GATEWAY",gateway)):
        print(route+"_CREDENTIAL_METADATA="+json.dumps(inspect(source),sort_keys=True))
    print("FULL_PRIME_CREDENTIAL_SCOPE=REQUIRES_FOUNDER_REVIEW")
    print("OLD_TOKEN_REVOCATION=NOT_VERIFIED")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("INVENTORY_INCONCLUSIVE="+type(exc).__name__)
        raise SystemExit(1)
