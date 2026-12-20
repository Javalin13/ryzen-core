"""Create a disabled, isolated persistent LUX identity on the existing VPS.

No policy, production claim, Git credential, service, or automatic trigger is
changed. The signing key and repository deploy key are distinct. GitHub vault
authorization is deliberately not configured by this installer.
"""
import base64
import fcntl
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

PRIME = "prime"
LUX = "ryz3n-lux"
PRIME_UID = 1001
ROOT = Path("/var/lib/ryz3n-lux-authority")
LOCK = Path("/run/ryz3n-lux-authority.prepare.lock")
CORE = Path("/home/prime/repos/ryzen-core")
POLICY = Path("/opt/ryz3n-prime-control/autowake-canary.json")
PILOT = Path("/var/lib/ryz3n-lux-ack-pilot-20261220/pilot.sqlite3")
PILOT_CHALLENGE = "49b2460a5b5d3c78d98ff2f5536ba30dfa837060c8ff7919e894f073f9b453ad"
PILOT_ACK = "39fd2d87fac837e8e7ff2c39d6d5702983c8e9142d4fa59e0c32586be413f6d7"
PILOT_KEY = "e875b0683a4d9c02070dfc03b62fde2a58838fce70b7b5bacf3354b79e5ff2dc"
VAULT = "Javalin13/ryzen-lux-authority"
SIGNER = ROOT/"secret/decision-ed25519.pem"
DEPLOY = ROOT/"secret/vault-read-ed25519"
PUBLIC = ROOT/"public/decision-ed25519.der"
METADATA = ROOT/"public/identity.json"
SPKI = bytes.fromhex("302a300506032b6570032100")
PRIVILEGED = {"root","sudo","admin","wheel","docker","lxd","lxc","disk","shadow",
              "libvirt","libvirt-qemu","incus","incus-admin","kvm"}
TRUSTED_PATHS = ("/etc","/etc/sudoers","/etc/sudoers.d","/usr/bin","/usr/sbin",
                 "/var/lib","/opt/ryz3n-prime-control","/root","/run")


class Refused(RuntimeError):
    pass


def need(test,label):
    if not test: raise Refused(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")


def command(args,timeout=30):
    return subprocess.run(list(map(str,args)),stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C","LC_ALL":"C"})


def checked(args,label,timeout=30):
    r=command(args,timeout)
    need(r.returncode==0,label)
    return r.stdout


def as_user(user,*args):
    return ["/usr/sbin/runuser","-u",user,"--","/usr/bin/env","-i",
            "PATH=/usr/sbin:/usr/bin:/sbin:/bin","LANG=C","LC_ALL=C",
            "HOME="+pwd.getpwnam(user).pw_dir,*args]


def trusted(path,kind="dir"):
    for p in (path,*path.parents):
        s=p.lstat()
        expected=stat.S_ISDIR if p!=path or kind=="dir" else stat.S_ISREG
        need(expected(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,
             "untrusted root path: "+p.name)


def exact(path,uid,gid,mode,kind):
    s=path.lstat()
    expected=stat.S_ISDIR if kind=="dir" else stat.S_ISREG
    need(expected(s.st_mode) and s.st_uid==uid and s.st_gid==gid
         and stat.S_IMODE(s.st_mode)==mode,"unexpected ownership/mode: "+path.name)


def user_exists(user):
    try: pwd.getpwnam(user); return True
    except KeyError: return False


def group_exists(group):
    try: grp.getgrnam(group); return True
    except KeyError: return False


def group_names(user):
    account=pwd.getpwnam(user)
    return {grp.getgrgid(gid).gr_name for gid in os.getgrouplist(user,account.pw_gid)}


def sudo_result(code,stdout,stderr):
    # The live host reported an explicit negative listing with a successful
    # list-query exit code. Accept only the complete, unambiguous English
    # denial for the exact account (no appended grant or warning).
    raw=b"\n".join(part.strip() for part in (stdout,stderr) if part.strip()).lower()
    if code in (0,1) and re.fullmatch(
            rb"user prime is not allowed to run sudo on [a-z0-9._-]+\.",raw):
        return "DENIED"
    if code==0: return "GRANTED_OR_REQUIRES_REVIEW"
    return "UNKNOWN"


def transport(raw):
    """Report only scheme and userinfo presence, never the remote or token."""
    try:
        value=raw.decode("utf-8").strip()
        if value.startswith(("https://","http://","ssh://")):
            u=urlsplit(value)
            return (u.scheme, bool(u.username or u.password))
        if re.fullmatch(r"[^@\s]+@[^:\s]+:.+",value):
            return ("ssh-scp",True)
    except (UnicodeError,ValueError):
        pass
    return ("unknown",False)


def pilot_binding(path):
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=5)
    try:
        row=db.execute("SELECT state,challenge,envelope,envelope_sha FROM pilot WHERE singleton=1").fetchone()
        need(row is not None and row[0]=="acknowledged" and row[3]==PILOT_ACK
             and isinstance(row[1],bytes) and isinstance(row[2],bytes)
             and sha(row[1])==PILOT_CHALLENGE and sha(row[2])==PILOT_ACK,
             "isolated pilot qualification differs")
    finally: db.close()


def verify_ed25519(raw):
    need(type(raw) is bytes and len(raw)==44 and raw.startswith(SPKI),"invalid Ed25519 SPKI key")
    result=sha(raw)
    need(result!=PILOT_KEY,"ephemeral pilot key prohibited")
    return result


def prime_gateway():
    runtime=f"/run/user/{PRIME_UID}"
    args=as_user(PRIME,"/usr/bin/env","XDG_RUNTIME_DIR="+runtime,
          "DBUS_SESSION_BUS_ADDRESS=unix:path="+runtime+"/bus",
          "/usr/bin/systemctl","--user","show","hermes-gateway.service",
          "-p","MainPID","-p","ActiveState")
    raw=checked(args,"cannot inspect PRIME gateway")
    values=dict(line.split("=",1) for line in raw.decode().splitlines() if "=" in line)
    need(values.get("ActiveState")=="active","PRIME gateway not active")
    pid=int(values["MainPID"]); need(pid>1,"invalid PRIME gateway PID")
    fields=dict(line.split(":",1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
    need({int(x) for x in fields["Uid"].split()}=={PRIME_UID},"PRIME gateway UID differs")
    for cap in ("CapEff","CapPrm","CapAmb","CapInh"):
        need(int(fields[cap].strip(),16)==0,"PRIME gateway capability set nonzero: "+cap)
    print("PRIME_GATEWAY_CAPABILITIES=NONE")


def preflight(fresh):
    need(os.geteuid()==0,"root operator required")
    need(not os.path.lexists(POLICY),"production AutoWake policy is present")
    trusted(PILOT,"file");pilot_binding(PILOT)
    print("PILOT_ACK_LEDGER=VERIFIED")
    account=pwd.getpwnam(PRIME)
    need(account.pw_uid==PRIME_UID,"unexpected PRIME UID")
    denied=sorted(group_names(PRIME)&PRIVILEGED)
    need(not denied,"PRIME privileged groups detected: "+",".join(denied))
    print("PRIME_PRIVILEGED_GROUPS=NONE")
    if Path("/usr/bin/sudo").exists():
        s=command(["/usr/bin/sudo","-n","-l","-U",PRIME])
        verdict=sudo_result(s.returncode,s.stdout,s.stderr)
        print("PRIME_SUDO="+verdict)
        need(verdict=="DENIED","PRIME sudo boundary needs review")
    else:
        print("PRIME_SUDO=NOT_INSTALLED")
    for name in TRUSTED_PATHS:
        if os.path.lexists(name):
            r=command(as_user(PRIME,"/usr/bin/test","-w",name))
            need(r.returncode==1,"PRIME write boundary unclear: "+name)
    print("PRIME_PROTECTED_PATH_WRITE_ACCESS=DENIED")
    prime_gateway()
    for p in (Path("/usr/bin/openssl"),Path("/usr/bin/ssh-keygen"),Path("/usr/sbin/useradd"),
              Path("/usr/sbin/nologin"),Path("/usr/sbin/runuser"),Path("/usr/bin/passwd")):
        need(p.is_file() and os.access(p,os.X_OK),"missing host prerequisite: "+p.name)
    trusted(ROOT.parent,"dir")
    if fresh:
        need(not user_exists(LUX) and not group_exists(LUX)
             and not os.path.lexists(ROOT),"LUX identity already exists or partial provisioning; refuse replacement")
    print("LUX_NAMESPACE="+("AVAILABLE" if fresh else "EXISTING"))
    git=as_user(PRIME,"/usr/bin/git","-C",str(CORE),"config","--get","remote.origin.url")
    scheme,userinfo=transport(checked(git,"cannot inspect PRIME Git transport metadata"))
    print("PRIME_GIT_TRANSPORT="+scheme)
    print("PRIME_GIT_URL_HAS_USERINFO="+("YES" if userinfo else "NO"))
    print("GITHUB_VAULT_ISOLATION=UNVERIFIED")
    print("PRODUCTION_POLICY_MODIFIED=NO")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")


def fsync_dir(path):
    fd=os.open(path,os.O_DIRECTORY|os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)


def write_new(path,raw,mode=0o644):
    with path.open("xb") as f:
        os.fchmod(f.fileno(),mode)
        f.write(raw);f.flush();os.fsync(f.fileno())
    fsync_dir(path.parent)


def layout(account):
    ROOT.mkdir(mode=0o710)
    os.chown(ROOT,0,account.pw_gid);ROOT.chmod(0o710)
    for sub in ("secret","state"):
        path=ROOT/sub;path.mkdir(mode=0o700)
        os.chown(path,account.pw_uid,account.pw_gid);path.chmod(0o700)
    path=ROOT/"public";path.mkdir(mode=0o750);os.chown(path,0,account.pw_gid);path.chmod(0o750)
    fsync_dir(ROOT);fsync_dir(ROOT.parent)


def verify_identity(account):
    need(account.pw_uid not in (0,PRIME_UID) and account.pw_dir==str(ROOT)
         and account.pw_shell=="/usr/sbin/nologin","unexpected LUX account identity")
    need(group_names(LUX)=={LUX},"LUX must have its own primary group only")
    password_status=checked(["/usr/bin/passwd","-S",LUX],"cannot inspect LUX password lock").split()
    need(len(password_status)>=2 and password_status[1]==b"L","LUX password must be locked")
    exact(ROOT,0,account.pw_gid,0o710,"dir")
    for sub in ("secret","state"):
        exact(ROOT/sub,account.pw_uid,account.pw_gid,0o700,"dir")
    exact(ROOT/"public",0,account.pw_gid,0o750,"dir")
    for p in (SIGNER,DEPLOY):
        exact(p,account.pw_uid,account.pw_gid,0o600,"file")
        need(command(as_user(PRIME,"/usr/bin/test","-r",str(p))).returncode==1,
             "PRIME private-key read boundary unclear")
    need(command(as_user(PRIME,"/usr/bin/test","-x",str(ROOT))).returncode==1,
         "PRIME can traverse LUX authority directory")
    print("PRIME_LUX_SECRET_ACCESS=DENIED")


def deploy_key_raw(line):
    parts=line.split()
    need(len(parts)>=2 and parts[0]=="ssh-ed25519","invalid SSH public key type")
    try: raw=base64.b64decode(parts[1],validate=True)
    except ValueError as exc:raise Refused("invalid SSH public key data") from exc
    # SSH binary encoding: length-prefixed algorithm string and 32-byte key.
    prefix=bytes.fromhex("0000000b")+b"ssh-ed25519"+bytes.fromhex("00000020")
    need(len(raw)==len(prefix)+32 and raw.startswith(prefix),"invalid SSH Ed25519 public key")
    return raw[-32:]


def fsync_file(path):
    fd=os.open(path,os.O_NOFOLLOW|os.O_RDONLY)
    try: os.fsync(fd)
    finally:os.close(fd)


def possession_probe(account,pub):
    challenge=b"RYZ3N-LUX-IDENTITY-SELFTEST/v1\0"+os.urandom(32)
    # This fixed, disjoint domain cannot represent an approval.
    with tempfile.TemporaryDirectory(prefix="identity-proof-",dir=ROOT/"state") as d:
        path=Path(d);os.chown(path,account.pw_uid,account.pw_gid)
        message=path/"challenge"
        write_new(message,challenge,0o600);os.chown(message,account.pw_uid,account.pw_gid)
        sig=checked(as_user(LUX,"/usr/bin/openssl","pkeyutl","-sign","-inkey",str(SIGNER),
                    "-rawin","-in",str(message)),"LUX possession proof signing failed")
        need(len(sig)==64,"wrong Ed25519 possession signature size")
    # Verify from a root-private directory against the original in-memory challenge.
    with tempfile.TemporaryDirectory(prefix="lux-identity-verify-") as d:
        path=Path(d)
        (path/"message").write_bytes(challenge)
        (path/"public.der").write_bytes(pub)
        (path/"sig").write_bytes(sig)
        checked(["/usr/bin/openssl","pkeyutl","-verify","-pubin","-keyform","DER",
                 "-inkey",path/"public.der","-rawin","-in",path/"message","-sigfile",path/"sig"],
                "LUX possession proof verification failed")
    print("LUX_SIGNING_KEY_POSSESSION=VERIFIED")


def prepare():
    # Serialize root operators without touching existing production state.
    trusted(LOCK.parent,"dir")
    fd=os.open(LOCK,os.O_CREAT|os.O_NOFOLLOW|os.O_RDWR,0o600)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and stat.S_IMODE(s.st_mode)==0o600,"untrusted prepare lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        preflight(fresh=True)
        checked(["/usr/sbin/useradd","--system","--user-group","--no-create-home",
                 "--home-dir",str(ROOT),"--shell","/usr/sbin/nologin",
                 "--comment","RYZ3N isolated LUX authority",LUX],"LUX account creation failed")
        print("LUX_ACCOUNT_CREATED=YES",flush=True)
        account=pwd.getpwnam(LUX)
        layout(account)
        checked(as_user(LUX,"/usr/bin/openssl","genpkey","-algorithm","ED25519","-out",str(SIGNER)),
                "decision signing-key generation failed")
        checked(as_user(LUX,"/usr/bin/ssh-keygen","-q","-t","ed25519","-N","",
                        "-C","ryz3n-lux-vault-readonly","-f",str(DEPLOY)),
                "vault read-only deploy-key generation failed")
        SIGNER.chmod(0o600);DEPLOY.chmod(0o600)
        # LUX derives public values; root never copies its private key material.
        pub=checked(as_user(LUX,"/usr/bin/openssl","pkey","-in",str(SIGNER),
                 "-pubout","-outform","DER"),"decision public-key derivation failed")
        key_id=verify_ed25519(pub)
        ssh=checked(as_user(LUX,"/usr/bin/ssh-keygen","-y","-f",str(DEPLOY)),
                    "SSH public-key derivation failed").decode().strip()
        parts=ssh.split()
        need(deploy_key_raw(ssh)!=pub[-32:],"signing and SSH keys must be distinct")
        # Never reproduce user-controlled comments.
        deploy_public=" ".join(parts[:2])+" ryz3n-lux-vault-readonly"
        verify_identity(account)
        possession_probe(account,pub)
        for key in (SIGNER,DEPLOY):fsync_file(key)
        fsync_dir(ROOT/"secret")
        write_new(PUBLIC,pub,0o640)
        os.chown(PUBLIC,0,account.pw_gid)
        data=dict(protocol="RYZ3N-LUX-AUTHORITY/1",issuer="RYZ3N-LUX",uid=account.pw_uid,
                  gid=account.pw_gid,signing_key_sha256=key_id,
                  signing_public_der_b64=base64.b64encode(pub).decode("ascii"),
                  vault=VAULT,vault_deploy_public_key=deploy_public,
                  vault_access_verified=False,production_authorized=False)
        write_new(METADATA,canonical(data)+b"\n",0o640)
        os.chown(METADATA,0,account.pw_gid)
        fsync_file(PUBLIC);fsync_file(METADATA);fsync_dir(ROOT/"public")
        status()
    finally:os.close(fd)


def status():
    need(os.geteuid()==0,"root operator required")
    need(not os.path.lexists(POLICY),"production AutoWake policy present")
    account=pwd.getpwnam(LUX);verify_identity(account)
    exact(PUBLIC,0,account.pw_gid,0o640,"file")
    exact(METADATA,0,account.pw_gid,0o640,"file")
    data=json.loads(METADATA.read_bytes())
    raw=PUBLIC.read_bytes()
    need(data["signing_key_sha256"]==verify_ed25519(raw)
         and data["signing_public_der_b64"]==base64.b64encode(raw).decode()
         and data["uid"]==account.pw_uid and data["gid"]==account.pw_gid
         and data["vault"]==VAULT and data["vault_access_verified"] is False
         and data["production_authorized"] is False,"identity metadata drift")
    actual=checked(as_user(LUX,"/usr/bin/openssl","pkey","-in",str(SIGNER),
                    "-pubout","-outform","DER"),"cannot derive persistent signing public key")
    ssh=checked(as_user(LUX,"/usr/bin/ssh-keygen","-y","-f",str(DEPLOY)),
                "cannot derive persistent deploy public key").decode()
    need(actual==raw and deploy_key_raw(ssh)==deploy_key_raw(data["vault_deploy_public_key"])
         and actual[-32:]!=deploy_key_raw(ssh),"persistent key or key separation differs")
    print("LUX_UID="+str(account.pw_uid))
    print("LUX_SIGNING_PUBLIC_KEY_SHA256="+data["signing_key_sha256"])
    print("LUX_VAULT_DEPLOY_PUBLIC_KEY="+data["vault_deploy_public_key"])
    print("VAULT_ACCESS_VERIFIED=NO")
    print("WATCHER_INSTALLED=NO")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")
    print("STATUS=LUX_PERSISTENT_IDENTITY_PREPARED_DISABLED")


def main():
    os.umask(0o077)
    need(len(sys.argv)==2 and sys.argv[1] in ("--check","--prepare","--status"),
         "choose --check, --prepare, or --status")
    if sys.argv[1]=="--check":
        preflight(fresh=True)
        print("STATUS=LUX_IDENTITY_PREFLIGHT_PASS")
    elif sys.argv[1]=="--prepare":
        prepare()
    else:status()


if __name__=="__main__":
    try:main()
    except (Refused,OSError,KeyError,ValueError,sqlite3.Error,subprocess.TimeoutExpired) as exc:
        # Never echo subprocess output or exception details that may contain credentials.
        print("BLOCKED: "+(str(exc) if isinstance(exc,Refused) else type(exc).__name__),file=sys.stderr)
        print("NO_AUTOMATIC_WAKE_AUTHORIZED; if account creation started, inspect partial state before retrying.",file=sys.stderr)
        raise SystemExit(1)
