#!/usr/bin/env python3
"""One-time operator installation of LUX-reviewed f2e0505.
Only two source files, exact before/after hashes; no Owner state or permission changes.
Synthetic staging tests passed per published evidence. Native live acceptance is pending.
"""
import hashlib, json, os, stat, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path("/opt/violet/hermes-src")
BACKUPS=Path("/root/violet-wire-recovery-20261203")
A="plugins/platforms/telegram/exclusive_dm.py"
B="gateway/authz_mixin.py"
G="gateway/session_ingress_context.py"
BEFORE={A:"b232df2f1b73ec4598a0834e8716d0d9e6c1a0a2a9dd27dcbcecabeb8a4bb9fe",B:"7da28d2780465e038c6faf3d99302bf183b48883f0e5261bc9879187063db8e0"}
AFTER={A:"b54028b89eb885056e2ab039ed41345a559b74160459835f013883b8dca2361e",B:"6aa024d8e1c4d71667b8ef22cf894f3dbf2776f2a4c9646daff4915cae2c09e7"}
GUARD="7bff76166aadd4e0f215c001bb4b6f8cadd33ff7e06db3701635f559aa87b9f6"
def sha(b):return hashlib.sha256(b).hexdigest()
def sc(*args):
    return subprocess.check_output(["/usr/bin/systemctl",*args],stderr=subprocess.PIPE,timeout=90,text=True).strip()
def unit():
    found=[]
    for line in sc("list-units","--all","--type=service","--no-legend","--plain","--no-pager").splitlines():
        if not line.split():continue
        name=line.split()[0]
        if "violet" in name.lower() and ("gateway" in name.lower() or "hermes" in name.lower()):
            if sc("show",name,"-p","User","--value")=="violet":found.append(name)
    if len(found)!=1:raise RuntimeError("VIOLET gateway not uniquely identified")
    return found[0]
def read(n):
    p=ROOT/n
    if p.resolve()!=p or not stat.S_ISREG(p.lstat().st_mode):raise RuntimeError("unexpected source type")
    return p.read_bytes(),p.stat()
def check_guard():
    if sha(read(G)[0])!=GUARD:raise RuntimeError("native guard differs")
def exact(raw,old,new):
    old,new=old.encode(),new.encode()
    if raw.count(old)!=1:raise RuntimeError("source anchor mismatch")
    return raw.replace(old,new,1)
def transform(n,raw):
    if n==A:
        raw=exact(raw,"source.platform != Platform.TELEGRAM or source.profile != cfg['profile']","source.platform != Platform.TELEGRAM or source.profile is not None")
        raw=exact(raw,"source.profile = cfg['profile']","source.profile = None")
    else:
        raw=exact(raw,"source.platform != Platform.TELEGRAM or source.profile != profile","source.platform != Platform.TELEGRAM or source.profile is not None")
    return raw
def put(n,raw,meta):
    p=ROOT/n
    if p.resolve()!=p:raise RuntimeError("source path changed")
    fd,tmp=tempfile.mkstemp(prefix=".violet-wire-",dir=p.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush()
            os.fchown(f.fileno(),meta["uid"],meta["gid"])
            os.fchmod(f.fileno(),meta["mode"])
            os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def start(u):
    sc("start",u)
    for _ in range(3):
        time.sleep(2)
        if sc("show",u,"-p","ActiveState","--value")!="active":raise RuntimeError("gateway not active")
def restore(backup,u):
    meta=json.loads((backup/"metadata.json").read_text())
    if meta["unit"]!=u:raise RuntimeError("backup unit mismatch")
    for n in BEFORE:
        raw=(backup/Path(n).name).read_bytes()
        if sha(raw)!=BEFORE[n]:raise RuntimeError("backup hash mismatch")
        if sha(read(n)[0]) not in (BEFORE[n],AFTER[n]):raise RuntimeError("source changed since install")
    sc("stop",u)
    for n in BEFORE:put(n,(backup/Path(n).name).read_bytes(),meta[n])
    for n in BEFORE:
        if sha(read(n)[0])!=BEFORE[n]:raise RuntimeError("rollback readback mismatch")
    start(u)
    print("ROLLBACK VERIFIED: original source and active gateway")
def main():
    if os.geteuid()!=0:raise SystemExit("explicit Founder root action required")
    if ROOT.resolve()!=ROOT or BACKUPS.resolve()!=BACKUPS:raise RuntimeError("unexpected source or backup path")
    u=unit()
    check_guard()
    if len(sys.argv)==3 and sys.argv[1]=="rollback":
        backup=Path(sys.argv[2])
        if backup.resolve()!=backup or backup.parent!=BACKUPS or not backup.name.startswith("wire-20261203-") or backup.stat().st_uid!=0 or backup.stat().st_mode&0o077:raise RuntimeError("invalid backup")
        restore(backup,u);return
    if sys.argv[1:]!=["install"]:raise SystemExit("install or rollback <backup>")
    originals={};candidates={};meta={"unit":u}
    for n in BEFORE:
        raw,st=read(n)
        if sha(raw)!=BEFORE[n]:raise RuntimeError("source fingerprint mismatch: "+n)
        c=transform(n,raw)
        if sha(c)!=AFTER[n]:raise RuntimeError("candidate fingerprint mismatch: "+n)
        compile(c,n,"exec")
        originals[n]=raw;candidates[n]=c
        meta[n]={"uid":st.st_uid,"gid":st.st_gid,"mode":stat.S_IMODE(st.st_mode)}
    if sc("show",u,"-p","ActiveState","--value")!="active":raise RuntimeError("gateway not active before install")
    BACKUPS.mkdir(mode=0o700,exist_ok=True)
    bs=BACKUPS.stat()
    if bs.st_uid!=0 or bs.st_mode&0o077:raise RuntimeError("backup directory not private")
    backup=Path(tempfile.mkdtemp(prefix="wire-20261203-",dir=BACKUPS))
    for n,raw in originals.items():(backup/Path(n).name).write_bytes(raw)
    (backup/"metadata.json").write_text(json.dumps(meta))
    print("BACKUP="+str(backup),flush=True)
    changed=False
    try:
        sc("stop",u)
        for n in BEFORE:
            if sha(read(n)[0])!=BEFORE[n]:raise RuntimeError("source drift after stop")
        check_guard()
        changed=True
        for n in BEFORE:put(n,candidates[n],meta[n])
        for n in AFTER:
            if sha(read(n)[0])!=AFTER[n]:raise RuntimeError("installed readback mismatch")
        check_guard()
        start(u)
    except BaseException:
        if changed:restore(backup,u)
        else:start(u)
        raise
    print("VIOLET WIRE PATCH INSTALLED; exact candidate hashes verified; gateway active.")
    print("LIVE OWNER ACCEPTANCE PENDING. No enrollment, memory or credential changes.")
if __name__=="__main__":main()
