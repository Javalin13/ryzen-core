"""Disabled LUX authority: isolated read-only vault access qualification.

No production config, claims, credentials, or remote refs modified. Git push
probes use --dry-run and disable local hooks; access refusal must be explicit.
Tested credential paths are not proof that no other credential exists.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import types

ROOT=Path("/var/lib/ryz3n-lux-authority")
PREPARE=Path("/root/ryz3n-lux-identity.py")
PREPARE_SHA="f855f7b83c28114c6ee302078662864ede58d02b1a61150148e505a5cdd8d5da"
KEY_ID="454ee83031187b60addd407ad5d4992a4d6024d8e2cea807aa35e55b710bd829"
LUX="ryz3n-lux"
PRIME="prime"
CORE="/home/prime/repos/ryzen-core"
CORE_URL="https://github.com/Javalin13/ryzen-core.git"
VAULT_HTTPS="https://github.com/Javalin13/ryzen-lux-authority.git"
VAULT_SSH="ssh://git@github.com/Javalin13/ryzen-lux-authority.git"
# GitHub Docs: GitHub's SSH key fingerprints (2026-12-20).
HOST_KEY="github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
HOST_FP="+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU"
DEPLOY=ROOT/"secret/vault-read-ed25519"
POLICY=Path("/opt/ryz3n-prime-control/autowake-canary.json")
SAFE_ENV={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C","LC_ALL":"C",
          "GIT_TERMINAL_PROMPT":"0","GH_PROMPT_DISABLED":"1","GCM_INTERACTIVE":"never"}

class Refused(RuntimeError):pass

def need(ok,label):
    if not ok:raise Refused(label)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def proc(argv,timeout=60,env=None):
    return subprocess.run(list(map(str,argv)),stdin=subprocess.DEVNULL,
         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,
         env=SAFE_ENV if env is None else env)

def require_success(result,label):
    need(result.returncode==0,label)
    return result.stdout

def root_file(path):
    for p in (path,*path.parents):
        s=p.lstat()
        good=stat.S_ISREG(s.st_mode) if p==path else stat.S_ISDIR(s.st_mode)
        need(good and s.st_uid==0 and not s.st_mode&0o022,"untrusted root file/path")
    return path.read_bytes()

def host_key_fingerprint(line):
    parts=line.split()
    need(len(parts)==3 and parts[:2]==["github.com","ssh-ed25519"],"unexpected pinned SSH host key")
    data=base64.b64decode(parts[2],validate=True)
    return base64.b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")

def explicit_read_denial(result):
    if result.returncode==0:return False
    msg=(result.stdout+result.stderr).lower()
    return (b"repository not found" in msg
            or b"could not read username for 'https://github.com'" in msg
            or b"authentication failed for 'https://github.com/" in msg
            or (b"the requested url returned error: 403" in msg
                and b"access to repository not granted" in msg))

def explicit_deploy_write_denial(result):
    if result.returncode==0:return False
    msg=(result.stdout+result.stderr).lower()
    return (b"the key you are authenticating with has been marked as read only" in msg
            or b"the key you are authenticating with has been marked as read-only" in msg)

def prepare_module():
    raw=root_file(PREPARE)
    need(sha(raw)==PREPARE_SHA,"installed identity provisioner digest differs")
    m=types.ModuleType("reviewed_lux_prepare")
    exec(compile(raw,str(PREPARE),"exec"),m.__dict__)
    m.preflight(fresh=False)
    m.status()
    data=json.loads(root_file(ROOT/"public/identity.json"))
    need(data["signing_key_sha256"]==KEY_ID and data["vault"]=="Javalin13/ryzen-lux-authority",
         "persistent identity binding differs")
    return m

def lux_git(m,path,ssh,*args):
    return proc(m.as_user(LUX,"/usr/bin/env","GIT_CONFIG_NOSYSTEM=1",
        "GIT_CONFIG_GLOBAL=/dev/null","GIT_TERMINAL_PROMPT=0",
        "GIT_SSH_COMMAND="+ssh,"/usr/bin/git","-C",str(path),
        "-c","core.hooksPath=/dev/null","-c","protocol.file.allow=never",
        "-c","protocol.ext.allow=never",*args))

def probe_lux(m):
    need(host_key_fingerprint(HOST_KEY)==HOST_FP,"pinned GitHub host fingerprint mismatch")
    acct=m.pwd.getpwnam(LUX)
    # Root-owned temporary host-key trust; LUX can read, PRIME cannot enter ROOT.
    with tempfile.TemporaryDirectory(prefix="vault-probe-",dir=ROOT/"public") as d:
        trust=Path(d);os.chown(trust,0,acct.pw_gid);trust.chmod(0o750)
        hostfile=trust/"known_hosts"
        m.write_new(hostfile,(HOST_KEY+"\n").encode(),0o640)
        os.chown(hostfile,0,acct.pw_gid)
        ssh=shlex.join(["/usr/bin/ssh","-F","/dev/null","-o","StrictHostKeyChecking=yes",
              "-o","HostKeyAlgorithms=ssh-ed25519","-o","UserKnownHostsFile="+str(hostfile),
              "-o","GlobalKnownHostsFile=/dev/null","-o","IdentitiesOnly=yes",
              "-o","BatchMode=yes","-o","PasswordAuthentication=no",
              "-o","KbdInteractiveAuthentication=no","-o","ConnectTimeout=15",
              "-o","ConnectionAttempts=1","-o","ProxyCommand=none",
              "-i",str(DEPLOY)])
        with tempfile.TemporaryDirectory(prefix="vault-probe-",dir=ROOT/"state") as d2:
            scratch=Path(d2);os.chown(scratch,acct.pw_uid,acct.pw_gid)
            # Check unauthenticated HTTPS, with no inherited credential helpers.
            anonymous=proc(m.as_user(LUX,"/usr/bin/env","GIT_CONFIG_NOSYSTEM=1",
                "GIT_CONFIG_GLOBAL=/dev/null","GIT_TERMINAL_PROMPT=0","GIT_ASKPASS=/bin/false",
                "/usr/bin/git","-C",str(scratch),"-c","credential.helper=",
                "ls-remote","--exit-code",VAULT_HTTPS,"refs/heads/main"))
            need(explicit_read_denial(anonymous),"vault public access or anonymous denial inconclusive")
            print("VAULT_ANONYMOUS_READ=DENIED")
            remote=lux_git(m,scratch,ssh,"ls-remote","--exit-code",VAULT_SSH,"refs/heads/main")
            raw=require_success(remote,"LUX SSH vault read failed; check read-only deploy key and main branch")
            match=re.fullmatch(rb"([0-9a-f]{40})\trefs/heads/main\n",raw)
            need(match is not None,"unexpected vault HEAD response")
            commit=match[1].decode()
            print("LUX_VAULT_READ=PASS")
            print("VAULT_MAIN_COMMIT="+commit)
            require_success(lux_git(m,scratch,ssh,"init","--bare","--quiet"),
                            "temporary LUX probe repository init failed")
            require_success(lux_git(m,scratch,ssh,"fetch","--no-tags","--depth=1",VAULT_SSH,
                                    "refs/heads/main"),"temporary vault fetch failed")
            actual=require_success(lux_git(m,scratch,ssh,"rev-parse","FETCH_HEAD"),
                                   "temporary vault revision absent").decode().strip()
            need(actual==commit,"vault main changed during access qualification")
            ref="refs/heads/ryz3n-lux-vault-permission-probe-"+os.urandom(8).hex()
            result=lux_git(m,scratch,ssh,"push","--dry-run","--no-verify",VAULT_SSH,commit+":"+ref)
            need(explicit_deploy_write_denial(result),"vault deploy key is writable or write denial inconclusive")
            print("LUX_VAULT_WRITE=DENIED_EXPLICIT_READ_ONLY_KEY")
            return commit

# Runs only as PRIME. Never print environment values, command output/URLs or
# credentials. The caller receives fixed verdicts. The actual gateway credential
# environment is replayed only into a Git child as the same service UID.
PRIME_PROBE=r"""
import json,os,subprocess,sys
core=sys.argv[1];core_url=sys.argv[2];vault=sys.argv[3];pid=sys.argv[4]
def run(env,args):
    return subprocess.run(['/usr/bin/git','-C',core,'-c','core.hooksPath=/dev/null',*args],
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          env=env,timeout=50,check=False)
def denied(r):
    msg=(r.stdout+r.stderr).lower()
    return r.returncode!=0 and (b'repository not found' in msg or
        b"could not read username for 'https://github.com'" in msg or
        b"authentication failed for 'https://github.com/" in msg
        or (b"the requested url returned error: 403" in msg
            and b"access to repository not granted" in msg))
def sane(r,expected):
    return r.returncode==0 and r.stdout.decode('utf-8','replace').strip().rstrip('/').removesuffix('.git').lower()==expected.removesuffix('.git').lower()
def probe(env):
    env=dict(env)
    env.update({'GIT_TERMINAL_PROMPT':'0','GH_PROMPT_DISABLED':'1','GCM_INTERACTIVE':'never',
                'LANG':'C','LC_ALL':'C'})
    # Refuse URL rewrites rather than testing a different destination.
    if not sane(run(env,['ls-remote','--get-url',vault]),vault):
        return {'vault':'URL_REWRITE_OR_UNKNOWN','core_write_dry_run':False}
    if not sane(run(env,['ls-remote','--get-url',core_url]),core_url):
        return {'vault':'CORE_URL_REWRITE_OR_UNKNOWN','core_write_dry_run':False}
    check=run(env,['ls-remote','--exit-code',vault,'refs/heads/main'])
    verdict='ALLOWED' if check.returncode==0 else ('DENIED' if denied(check) else 'UNKNOWN')
    ref='refs/heads/ryz3n-lux-boundary-probe-'+os.urandom(8).hex()
    write=run(env,['push','--dry-run','--no-verify',core_url,'HEAD:'+ref])
    return {'vault':verdict,'core_write_dry_run':write.returncode==0}
try:
    clean=probe(dict(os.environ))
    raw=open('/proc/'+pid+'/environ','rb').read(2_000_001)
    if len(raw)>2_000_000:raise RuntimeError('oversized environment')
    gateway={os.fsdecode(k):os.fsdecode(v) for part in raw.split(b'\x00') if b'=' in part
             for k,v in [part.split(b'=',1)]}
    if not gateway:raise RuntimeError('gateway environment unavailable')
    print(json.dumps({'clean':clean,'gateway':probe(gateway)}))
except Exception:
    print(json.dumps({'error':'PRIME_ROUTE_PROBE_INCONCLUSIVE'}))
    raise SystemExit(1)
"""

def probe_prime(m):
    runtime="/run/user/1001"
    r=proc(m.as_user(PRIME,"/usr/bin/env","XDG_RUNTIME_DIR="+runtime,
          "DBUS_SESSION_BUS_ADDRESS=unix:path="+runtime+"/bus",
          "/usr/bin/systemctl","--user","show","hermes-gateway.service","-p","MainPID","--value"))
    pid=require_success(r,"PRIME gateway PID unavailable").decode().strip()
    need(re.fullmatch(r"[1-9][0-9]*",pid) is not None,"invalid gateway PID")
    need(Path("/proc",pid).stat().st_uid==1001,"gateway owner differs")
    result=proc(m.as_user(PRIME,"/usr/bin/python3","-I","-B","-c",PRIME_PROBE,
                         CORE,CORE_URL,VAULT_HTTPS,pid),timeout=230)
    raw=require_success(result,"PRIME effective route probe inconclusive")
    data=json.loads(raw)
    for route in ("clean","gateway"):
        verdict=data[route]["vault"]
        need(verdict in ("ALLOWED","DENIED","UNKNOWN","URL_REWRITE_OR_UNKNOWN","CORE_URL_REWRITE_OR_UNKNOWN"),
             "unexpected PRIME probe verdict")
        print("PRIME_"+route.upper()+"_VAULT_READ="+verdict)
        print("PRIME_"+route.upper()+"_CORE_WRITE_DRY_RUN="+("PASS" if data[route]["core_write_dry_run"] else "UNCONFIRMED"))
    need(data["clean"]["vault"]==data["gateway"]["vault"]=="DENIED",
         "PRIME has vault access or access denial is inconclusive; review credential scope")
    need(data["gateway"]["core_write_dry_run"] is True,
         "actual PRIME gateway write credential was not positively demonstrated")
    current=proc(m.as_user(PRIME,"/usr/bin/env","XDG_RUNTIME_DIR="+runtime,
          "DBUS_SESSION_BUS_ADDRESS=unix:path="+runtime+"/bus",
          "/usr/bin/systemctl","--user","show","hermes-gateway.service","-p","MainPID","--value"))
    need(require_success(current,"PRIME gateway PID recheck failed").decode().strip()==pid,
         "PRIME gateway changed during probe")
    return data

def main():
    need(os.geteuid()==0,"root operator required")
    need(sys.argv[1:]==["--check"],"use --check")
    os.umask(0o077)
    m=prepare_module()
    commit=probe_lux(m)
    routes=probe_prime(m)
    need(not os.path.lexists(POLICY),"production AutoWake policy appeared")
    print("VAULT_TESTED_GIT_ACCESS_BOUNDARY=PASS")
    print("FULL_PRIME_CREDENTIAL_SCOPE=REQUIRES_REVIEW")
    print("PRODUCTION_POLICY_MODIFIED=NO")
    print("PRODUCTION_REMOTE_REFS_MODIFIED=NO")
    print("WATCHER_INSTALLED=NO")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")
    print("STATUS=LUX_VAULT_TRANSPORT_PROBE_PASS_DISABLED")

if __name__=="__main__":
    try:main()
    except (Refused,OSError,KeyError,ValueError,subprocess.TimeoutExpired) as exc:
        print("BLOCKED: "+(str(exc) if isinstance(exc,Refused) else type(exc).__name__),file=sys.stderr)
        print("AUTOMATIC_WAKE_AUTHORIZED=NO",file=sys.stderr)
        raise SystemExit(1)
