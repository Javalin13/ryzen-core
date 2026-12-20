"""RYZ3N LUX persistent watcher, bounded TEST-ONLY commissioning v1.

No production claim, policy, execution ingress or remote write capability.
Root pre-authorizes exactly two expiring challenges. Vault writers deliver
exact ACK_TEST_ONLY requests. LUX signs transport acknowledgements locally.
"""
import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shlex
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path("/var/lib/ryz3n-lux-authority")
INSTALL = Path("/opt/ryz3n-lux-watcher")
LUX = "ryz3n-lux"
PRIME = "prime"
KEY_ID = "454ee83031187b60addd407ad5d4992a4d6024d8e2cea807aa35e55b710bd829"
PUBLIC = ROOT / "public/decision-ed25519.der"
PRIVATE = ROOT / "secret/decision-ed25519.pem"
DEPLOY = ROOT / "secret/vault-read-ed25519"
BATCH = ROOT / "public/watcher-qualification.json"
STATE = ROOT / "state"
DB = STATE / "watcher-qualification.sqlite3"
POLICY = Path("/opt/ryz3n-prime-control/autowake-canary.json")
VAULT = "ssh://git@github.com/Javalin13/ryzen-lux-authority.git"
HOST_LINE = "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
HOST_FP = "+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU"
PROTOCOL = "RYZ3N-LUX-WATCHER-QUALIFICATION/1"
DOMAIN = PROTOCOL.encode() + b"\0"
TTL = 7200
MAX = 8192
SPKI = bytes.fromhex("302a300506032b6570032100")
SERVICE = "ryz3n-lux-qualification.service"
TIMER = "ryz3n-lux-qualification.timer"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}

class Refused(ValueError):
    pass

def need(ok, reason):
    if not ok:
        raise Refused(reason)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")

def unique(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, "duplicate JSON key")
        out[k] = v
    return out

def parse(raw):
    need(type(raw) is bytes and 0 < len(raw) <= MAX, "invalid document size")
    obj = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
    need(type(obj) is dict and raw == canon(obj), "noncanonical document")
    return obj

def hexstr(v, n):
    return type(v) is str and re.fullmatch("[0-9a-f]{%d}" % n, v) is not None

def epoch(v):
    return type(v) is int and 0 <= v < 4102444800

def new_batch(now, key_id=KEY_ID):
    need(epoch(now), "invalid clock")
    batch_id = secrets.token_hex(32)
    return {"protocol": PROTOCOL, "key_id": key_id, "batch_id": batch_id,
            "issued_at": now, "expires_at": now + TTL,
            "slots": [{"ordinal": i, "nonce": secrets.token_hex(32)} for i in (0, 1)]}

def validate_batch(b, key_id=KEY_ID):
    need(type(b) is dict and set(b) == {"protocol","key_id","batch_id","issued_at","expires_at","slots"}, "batch fields differ")
    need(b["protocol"] == PROTOCOL and b["key_id"] == key_id and hexstr(b["batch_id"], 64), "batch authority differs")
    need(epoch(b["issued_at"]) and epoch(b["expires_at"]) and b["expires_at"]-b["issued_at"] == TTL, "invalid lifetime")
    s = b["slots"]
    need(type(s) is list and len(s) == 2, "qualification budget differs")
    for i, slot in enumerate(s):
        need(type(slot) is dict and set(slot) == {"ordinal","nonce"}
             and type(slot["ordinal"]) is int and slot["ordinal"] == i
             and hexstr(slot["nonce"], 64), "invalid slot")
    need(s[0]["nonce"] != s[1]["nonce"], "duplicate nonce")

def request(b, i):
    return {"batch": b, "ordinal": i, "decision": "ACK_TEST_ONLY"}

def cmd(args, env=None, timeout=30):
    return subprocess.run(list(map(str, args)), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=ENV if env is None else env, timeout=timeout, check=False)

def checked(args, reason, env=None, timeout=30):
    r = cmd(args, env, timeout)
    need(r.returncode == 0, reason)
    return r.stdout

def crypto(body, key, verify_sig=None):
    with tempfile.TemporaryDirectory(prefix="lux-watch-crypto-") as d:
        p = Path(d)
        (p/"message").write_bytes(DOMAIN + canon(body))
        args = ["/usr/bin/openssl","pkeyutl"]
        if verify_sig is None:
            sig = checked(args+["-sign","-inkey",key,"-rawin","-in",p/"message"], "signing failed")
            need(len(sig) == 64, "invalid signature length")
            return sig
        (p/"key.der").write_bytes(key)
        (p/"signature").write_bytes(verify_sig)
        checked(args+["-verify","-pubin","-keyform","DER","-inkey",p/"key.der","-rawin",
                      "-in",p/"message","-sigfile",p/"signature"], "signature verification failed")

def sign(b, i, commit, raw, now, private, pub):
    validate_batch(b, sha(pub))
    need(hexstr(commit,40), "invalid vault commit")
    need(raw == canon(request(b,i)), "vault request differs")
    need(epoch(now) and b["issued_at"] <= now < b["expires_at"], "challenge not current")
    body = {"request": request(b,i), "vault_commit": commit, "request_sha256": sha(raw),
            "signed_at": now, "disposition": "ACK_TEST_ONLY"}
    envelope = canon({"body": body, "signature": base64.b64encode(crypto(body,private)).decode("ascii")})
    verify(envelope,b,i,pub,now)
    return envelope

def verify(raw, b, i, pub, now):
    need(len(pub)==44 and pub.startswith(SPKI), "invalid Ed25519 public key")
    validate_batch(b,sha(pub))
    e = parse(raw)
    need(set(e) == {"body","signature"} and type(e["body"]) is dict, "malformed envelope")
    body = e["body"]
    need(set(body) == {"request","vault_commit","request_sha256","signed_at","disposition"}, "malformed body")
    need(canon(body["request"]) == canon(request(b,i)) and body["disposition"] == "ACK_TEST_ONLY", "out of scope")
    need(hexstr(body["vault_commit"],40) and body["request_sha256"] == sha(canon(request(b,i))), "evidence binding differs")
    t = body["signed_at"]
    need(epoch(now) and epoch(t) and b["issued_at"] <= t < b["expires_at"] and t <= now, "invalid signing time")
    need(type(e["signature"]) is str, "invalid signature encoding")
    sig = base64.b64decode(e["signature"],validate=True)
    need(len(sig)==64 and base64.b64encode(sig).decode()==e["signature"], "invalid signature encoding")
    crypto(body,pub,sig)
    return body

def ledger(path):
    if path.exists() or path.is_symlink():
        s=path.lstat()
        need(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o600, "untrusted ledger")
    db=sqlite3.connect(path,timeout=10,isolation_level=None)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE IF NOT EXISTS ack (ordinal INTEGER PRIMARY KEY CHECK(ordinal IN (0,1)), nonce TEXT NOT NULL UNIQUE, envelope BLOB NOT NULL)")
    return db

def verified_rows(db,b,pub,now):
    rows=db.execute("SELECT ordinal,nonce,envelope FROM ack ORDER BY ordinal").fetchall()
    need(len(rows)<=2,"invalid ledger size")
    for i,(ordinal,nonce,raw) in enumerate(rows):
        need(ordinal==i and nonce==b["slots"][i]["nonce"],"ledger sequence differs")
        verify(raw,b,i,pub,now)
    return rows

def process_one(path,b,pub,private,fetch,clock=time.time):
    validate_batch(b,sha(pub))
    with contextlib.closing(ledger(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            rows=verified_rows(db,b,pub,int(clock()))
            i=len(rows)
            if i==2:
                db.commit()
                return "COMPLETE"
            now=int(clock())
            if not b["issued_at"]<=now<b["expires_at"]:
                db.commit()
                return "EXPIRED"
            result=fetch(b,i)
            if result is None:
                db.commit()
                return "WAITING"
            commit,raw=result
            envelope=sign(b,i,commit,raw,int(clock()),private,pub)
            db.execute("INSERT INTO ack VALUES(?,?,?)",(i,b["slots"][i]["nonce"],envelope))
            db.commit()
            return "ACK_"+str(i)
        except BaseException:
            db.rollback()
            raise

def exact(path,uid,mode,directory=False):
    st=path.lstat()
    need((stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))
         and st.st_uid==uid and stat.S_IMODE(st.st_mode)==mode,"unexpected ownership/mode: "+path.name)
    return st

def trusted(path,directory=False):
    for p in (path,*path.parents):
        s=p.lstat()
        need((stat.S_ISDIR(s.st_mode) if p!=path or directory else stat.S_ISREG(s.st_mode))
             and s.st_uid==0 and not s.st_mode&0o022,"untrusted path: "+p.name)

def safe_write(path,raw,mode,uid=0,gid=0):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,"wb") as f:
        os.fchown(f.fileno(),uid,gid)
        os.fchmod(f.fileno(),mode)
        f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def account():
    a=pwd.getpwnam(LUX)
    need(a.pw_uid==995 and a.pw_dir==str(ROOT) and a.pw_shell=="/usr/sbin/nologin","LUX account differs")
    return a

def read_batch():
    trusted(BATCH)
    exact(BATCH,0,0o640)
    b=parse(BATCH.read_bytes())
    validate_batch(b)
    return b

def identity():
    a=account()
    trusted(ROOT,directory=True)
    exact(ROOT,0,0o710,True)
    exact(ROOT/"public",0,0o750,True)
    exact(STATE,a.pw_uid,0o700,True)
    exact(ROOT/"secret",a.pw_uid,0o700,True)
    for p in (PRIVATE,DEPLOY): exact(p,a.pw_uid,0o600)
    trusted(PUBLIC)
    exact(PUBLIC,0,0o640)
    pub=PUBLIC.read_bytes()
    need(len(pub)==44 and pub.startswith(SPKI) and sha(pub)==KEY_ID,"public key mismatch")
    return a,pub

def fetch_vault(b,i):
    nonce=b["slots"][i]["nonce"]
    need(hexstr(nonce,64),"invalid nonce")
    path="qualification/requests/"+nonce+".json"
    trust=INSTALL/"known_hosts"
    trusted(trust)
    need(trust.read_bytes()==(HOST_LINE+"\n").encode(),"host key drift")
    ssh=shlex.join(["/usr/bin/ssh","-F","/dev/null","-o","StrictHostKeyChecking=yes",
         "-o","HostKeyAlgorithms=ssh-ed25519","-o","UserKnownHostsFile="+str(trust),
         "-o","GlobalKnownHostsFile=/dev/null","-o","IdentitiesOnly=yes","-o","BatchMode=yes",
         "-o","PasswordAuthentication=no","-o","KbdInteractiveAuthentication=no",
         "-o","ConnectTimeout=15","-o","ConnectionAttempts=1","-o","ProxyCommand=none","-i",str(DEPLOY)])
    with tempfile.TemporaryDirectory(prefix="lux-watch-fetch-",dir=STATE) as d:
        env=ENV|{"HOME":d,"GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null",
                 "GIT_TERMINAL_PROMPT":"0","GIT_SSH_COMMAND":ssh}
        git=["/usr/bin/git","-C",d,"-c","core.hooksPath=/dev/null","-c","protocol.file.allow=never","-c","protocol.ext.allow=never"]
        checked(git+["init","--bare","--quiet"],"scratch init failed",env)
        checked(git+["fetch","--quiet","--no-tags","--depth=1",VAULT,"refs/heads/main"],"vault fetch failed",env,60)
        commit=checked(git+["rev-parse","FETCH_HEAD"],"vault commit missing",env).decode().strip()
        need(hexstr(commit,40),"invalid remote commit")
        entry=checked(git+["ls-tree",commit,"--",path],"vault tree inspection failed",env)
        if not entry:return None
        match=re.fullmatch(rb"100644 blob ([0-9a-f]{40})\t"+path.encode()+rb"\n",entry)
        need(match is not None,"request must be an ordinary blob")
        obj=match[1].decode()
        size=int(checked(git+["cat-file","-s",obj],"request size unavailable",env))
        need(0<size<=MAX,"request exceeds bound")
        return commit,checked(git+["cat-file","blob",obj],"request unavailable",env)

SERVICE_TEXT = """[Unit]
Description=RYZ3N LUX bounded qualification watcher (test only)
[Service]
Type=oneshot
User=ryz3n-lux
Group=ryz3n-lux
UMask=0077
ExecStart=/usr/bin/python3 -I -B /opt/ryz3n-lux-watcher/lux_watcher.py --poll
TimeoutStartSec=150
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadWritePaths=/var/lib/ryz3n-lux-authority/state
"""
TIMER_TEXT = """[Unit]
Description=RYZ3N LUX qualification polling (never production)
[Timer]
OnActiveSec=1s
OnUnitInactiveSec=30s
AccuracySec=1s
Unit=ryz3n-lux-qualification.service
[Install]
WantedBy=timers.target
"""

def as_lux(*args):
    return ["/usr/sbin/runuser","-u",LUX,"--","/usr/bin/env","-i",
            "PATH=/usr/bin:/bin","LANG=C","LC_ALL=C","HOME="+str(ROOT),*args]

def root_check():
    need(os.geteuid()==0,"root operator required")
    need(not os.path.lexists(POLICY),"production AutoWake policy present")
    a,pub=identity()
    key=base64.b64decode(HOST_LINE.split()[2],validate=True)
    need(base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip("=")==HOST_FP,"host key fingerprint differs")
    for p in (PRIVATE,DEPLOY):
        r=cmd(["/usr/sbin/runuser","-u",PRIME,"--","/usr/bin/test","-r",p])
        need(r.returncode==1,"PRIME secret isolation unclear")
    print("IDENTITY_AND_KEY_BOUNDARY=PASS")
    return a,pub

def install():
    a,_=root_check()
    trusted(Path("/opt"),True)
    trusted(Path("/etc/systemd/system"),True)
    trusted(Path(__file__))
    targets=[INSTALL,Path("/etc/systemd/system")/SERVICE,Path("/etc/systemd/system")/TIMER,BATCH,DB]
    need(not any(os.path.lexists(p) for p in targets),"watcher namespace exists; inspect partial state")
    INSTALL.mkdir(mode=0o755)
    INSTALL.chmod(0o755)  # root umask is deliberately 077; LUX must traverse code directory
    safe_write(INSTALL/"lux_watcher.py",Path(__file__).read_bytes(),0o644)
    safe_write(INSTALL/"known_hosts",(HOST_LINE+"\n").encode(),0o644)
    safe_write(targets[1],SERVICE_TEXT.encode(),0o644)
    safe_write(targets[2],TIMER_TEXT.encode(),0o644)
    checked(["/usr/bin/systemd-analyze","verify",targets[1],targets[2]],"systemd unit verification failed",timeout=60)
    checked(["/usr/bin/systemctl","daemon-reload"],"daemon reload failed")
    need(cmd(["/usr/bin/systemctl","is-active","--quiet",TIMER]).returncode==3,"timer state unclear")
    checked(as_lux("/usr/bin/test","-r",INSTALL/"lux_watcher.py"),"LUX cannot read installed program")
    checked(as_lux("/usr/bin/test","-r",INSTALL/"known_hosts"),"LUX cannot read pinned host key")
    print("WATCHER_INSTALLED_DISABLED=YES")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")

def prepare_batch():
    a,_=root_check()
    trusted(INSTALL/"lux_watcher.py")
    need(not os.path.lexists(BATCH) and not os.path.lexists(DB),"existing batch/ledger; preserve history")
    b=new_batch(int(time.time()))
    safe_write(BATCH,canon(b),0o640,gid=a.pw_gid)
    print("QUALIFICATION_BUDGET=2")
    # These are public challenge values, not keys or tokens. Publish only to private vault.
    for i in (0,1):
        print("VAULT_PATH_"+str(i)+"=qualification/requests/"+b["slots"][i]["nonce"]+".json")
        print("VAULT_REQUEST_"+str(i)+"="+canon(request(b,i)).decode())
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")

def poll():
    a,pub=identity()
    need(os.geteuid()==a.pw_uid,"watcher must run as LUX")
    if not BATCH.exists():
        print("QUALIFICATION_STATE=NOT_PREPARED");return
    b=read_batch()
    result=process_one(DB,b,pub,PRIVATE,fetch_vault)
    print("QUALIFICATION_STATE="+result)
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")

def status():
    a,pub=identity()
    need(os.geteuid()==a.pw_uid,"status must run as LUX")
    b=read_batch()
    if not DB.exists():
        print("ACK_COUNT=0");return
    # Open readonly; do not initialize or alter the durable journal.
    exact(DB,a.pw_uid,0o600)
    with contextlib.closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True)) as db:
        rows=verified_rows(db,b,pub,int(time.time()))
    for i,nonce,raw in rows:
        body=verify(raw,b,i,pub,int(time.time()))
        print("ACK_"+str(i)+"_SHA256="+sha(raw))
        print("ACK_"+str(i)+"_VAULT_COMMIT="+body["vault_commit"])
    print("ACK_COUNT="+str(len(rows)))
    print("QUALIFICATION_COMPLETE="+("YES" if len(rows)==2 else "NO"))
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")

def main():
    os.umask(0o077)
    need(len(sys.argv)==2,"one mode required")
    mode=sys.argv[1]
    if mode=="--install-disabled": install()
    elif mode=="--prepare-batch":prepare_batch()
    elif mode=="--poll":poll()
    elif mode=="--status":status()
    else:raise Refused("unknown mode")

if __name__=="__main__":
    try: main()
    except (Refused,OSError,ValueError,TypeError,KeyError,sqlite3.Error,subprocess.TimeoutExpired) as exc:
        # Never output Git stderr or arbitrary untrusted values.
        print("BLOCKED="+(str(exc) if isinstance(exc,Refused) else type(exc).__name__),file=sys.stderr)
        print("AUTOMATIC_WAKE_AUTHORIZED=NO",file=sys.stderr)
        raise SystemExit(1)
