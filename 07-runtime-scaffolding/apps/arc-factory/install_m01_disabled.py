"""Founder-operated M01 disabled-only cutover from the prepared 3-file journal.
Requires explicit --apply. No automatic wake policy, directive or LUX decision
is created. Cooperative maintenance only; never run concurrently with updates.
"""
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import pwd
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

BASE = "af854747c239b7069d0957e6f83598d18bfec1ec"
GATE = "b82e67c7b270c07e46b31ff27da5e11c593f11d2"
REPO = "/home/prime/repos/ryzen-core"
PREFIX = "07-runtime-scaffolding/apps/arc-factory/diagnostics/r05-exact-dispatcher-stage/"
MAINT = Path("/var/lib/ryz3n-r05-maintenance")
CTRL = Path("/opt/ryz3n-prime-control")
HOME = Path("/home/prime/.hermes")
MANUAL = b"0d36ed9d606827d08c0a34ca2925ecbcaead69f2"
RECEIPT = "dc5cd23947f28edd88d9613040020712db248017"
PAIRS = {
    "autobridge_native_ingress.py": ("b29d946b8c0dfb05b75fbc4522fa7f6873f859df656c17c06a0cae3b68086ee4","dd6809c19cb3827df36c1e9039870d81e1653ed0c5461e8c866375010926d48b"),
    "autobridge_auto_host.py": ("76ca5092b7834379344953be8a2b46c0c7285c418ce15e4ebad4ac99a4e1c775","5b455cd9a069bfa701d5f69b17620592f36b01d489b26f008f8f6f936a58dda8"),
    "autobridge_hermes_route.py": ("e869eaf883add5e0b51b62e2174c00aa41ec3efe7a6bf7a96aa8d3b5d6658180","ecd9710edc613d32a8dc6e495bf171ce833be0fee727efcc29fa084a707ca96e"),
}
SUPPORT = {
    "deployment_transaction.py":"892cf5ff742713324882fb42da807fbc5cafd0f510eb1547f95d69de9a2c6bfd",
    "prepare_production_journal.py":"9c3472a71a1513167e9ffcf1185e1ac8eaf0982500154e6de04d1672f94c58e6",
    "inspect_maintenance.py":"e5064bdb093521070df4f128515544f219ab2a804abdb41659d7c109ca54140c",
    "rehearse_host_transaction.py":"e4a9a85e2ae8042dbcd12d535b24d2d5baece47aeff795735d59635faf567658",
    "qualify_runtime_boundary.py":"f3a3c903b1f7d43b1194872b50ef080722f9fac77ebb544cee6f6ca90c3a25ed",
    "rehearse_native_drain.py":"f17aa9a2c45323453a9fb5f5e2ab8a3f28f80e30651c2dc5b7837662482102ba",
    "rehearse_prime_restart.py":"1540a61e0b17655e0ac5901da826df6d1e6e9136b377774a332a6b4eeda5963c",
    "production_host_adapter.py":"a9d6d0650bd49316f1d53230571b83e2e1d749bac545a8379f3600b513ef0b0a",
    "production_maintenance.py":"c616141948597a86153ca204321cbc88db50c751f98e868c893915d678f16165",
    "install_disabled.py":"212c6f9c73680dadd255d4e70072302e7776e449792bcbbcb01c15c6698576c2",
    "operational_writer_gate.py":"52421bc0aa5fd9231fa2699850215a098f4c13d3f031efe7051e93c01eb44685",
}
ACTIVATORS = {
    "pk-debconf-helper.socket":"pk-debconf-helper.service",
    "snapd.session-agent.socket":"snapd.session-agent.service",
    "launchpadlib-cache-clean.timer":"launchpadlib-cache-clean.service",
}
RUNUSER = ["/usr/sbin/runuser","-u","prime","--"]

def require(ok, msg):
    if not ok: raise RuntimeError(msg)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def trusted(path):
    require(path.is_absolute() and path.resolve()==path, "noncanonical trusted path")
    for p in (path,*path.parents):
        st=p.lstat()
        require(st.st_uid==0 and not st.st_mode&0o022, "untrusted path: "+p.name)

def save(path, raw):
    with open(path,"xb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)

def source(commit,name):
    return subprocess.check_output(RUNUSER+["/usr/bin/git","-C",REPO,"show",commit+":"+PREFIX+name],timeout=30)

def load(name,path):
    trusted(path)
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec); sys.modules[name]=mod
    spec.loader.exec_module(mod)
    return mod

def support(slot):
    root=Path(tempfile.mkdtemp(prefix="m01-tools-",dir=slot))
    for name,want in SUPPORT.items():
        raw=source(GATE if name=="operational_writer_gate.py" else BASE,name)
        require(sha(raw)==want,"support source mismatch: "+name)
        save(root/name,raw)
    return root

def journal_check(tx,journal):
    trusted(journal)
    rows=tx._load(journal)
    require(len(rows)==len(PAIRS),"journal size differs")
    for row,target,old,new in rows:
        name=row["name"]
        require(name in PAIRS and target==CTRL/name,"journal target differs")
        require((sha(old),sha(new))==PAIRS[name],"journal bytes differ: "+name)
        require(row["old_meta"]==row["new_meta"]=={"uid":0,"gid":0,"mode":0o644},"journal metadata differs")
        require(not os.listxattr(target,follow_symlinks=False),"extended source metadata")
    require({r["name"] for r,_,_,_ in rows}==set(PAIRS),"journal set differs")
    return tx.inspect(journal)

def manual_only(tx):
    raw,meta=tx._regular(CTRL/"manual_consume.blob")
    return (not os.path.lexists(CTRL/"autowake-canary.json") and raw is not None
            and raw.strip()==MANUAL and meta["uid"]==0 and not meta["mode"]&0o022)

def activator_status(prep,service,unit,target):
    d=prep.show(service.command,unit,("Id","LoadState","ActiveState","SubState","FragmentPath","DropInPaths","Triggers","RequiredBy","BoundBy","ConsistsOf","PropagatesStopTo"))
    require(d["Id"]==unit and d["LoadState"]=="loaded","unreviewed activator identity: "+unit)
    require(d["FragmentPath"]=="/usr/lib/systemd/user/"+unit and not d["DropInPaths"],"activator unit drift: "+unit)
    trusted(Path(d["FragmentPath"]))
    require(set(d["Triggers"].split())=={target},"unexpected trigger: "+unit)
    for key in ("RequiredBy","BoundBy","ConsistsOf","PropagatesStopTo"):
        require(set(d[key].split())<={target},"unexpected stop dependency: "+unit)
    dep=prep.show(service.command,target,("Id","ActiveState","SubState"))
    require(dep["Id"]==target and dep["ActiveState"]=="inactive" and dep["SubState"]=="dead","trigger target not idle: "+target)
    require(d["ActiveState"] in ("inactive","active"),"activator transition: "+unit)
    if d["ActiveState"]=="active":
        require(d["SubState"]==("waiting" if unit.endswith(".timer") else "listening"),"activator not idle: "+unit)
    return d["ActiveState"]=="active"

DB_HELPER=r"""
import hashlib,json,os,pathlib,sqlite3,stat,sys,tempfile
from contextlib import closing
from pathlib import Path
db=Path('/home/prime/.hermes/ryz3n-autobridge/master-claims.sqlite3')
for p in (db.parent,db,*[Path(str(db)+x) for x in ('-journal','-wal','-shm') if os.path.lexists(str(db)+x)]):
    st=p.lstat()
    assert st.st_uid==os.geteuid() and not st.st_mode&0o077
    assert stat.S_ISDIR(st.st_mode) if p==db.parent else stat.S_ISREG(st.st_mode)
def inspect(path,need_tables=False):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA query_only=ON'); c.execute('BEGIN')
        assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        a=c.execute('SELECT * FROM wake_claims ORDER BY digest').fetchall()
        b=c.execute('SELECT * FROM wake_missions ORDER BY digest').fetchall()
        assert a and all(x[3]=='receipted' for x in a)
        assert any(x[4]==sys.argv[3] for x in a)
        existing={x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ('wake_qualification','wake_qualification_slots'):
            if t in existing: assert c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0]==0
            else: assert not need_tables
        return hashlib.sha256(json.dumps([a,b],separators=(',',':')).encode()).hexdigest()
mode=sys.argv[1]
if mode=='snapshot':
    with tempfile.TemporaryDirectory(prefix='m01-cutover-db-') as tmp:
        snapshot=Path(tmp)/'snapshot.sqlite3'
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as src:
            src.execute('PRAGMA query_only=ON')
            with closing(sqlite3.connect(snapshot)) as dst: src.backup(dst)
        fp=inspect(snapshot)
        assert snapshot.stat().st_size<=64*1024*1024
        sys.stdout.buffer.write(fp.encode()+b'\n'+snapshot.read_bytes())
else:
    fp=inspect(db)
    if sys.argv[2]: assert fp==sys.argv[2], 'claim rows changed'
    if mode=='migrate':
        with tempfile.TemporaryDirectory(prefix='m01-cache-') as tmp:
            sys.pycache_prefix=tmp
            sys.path.insert(0,'/opt/ryz3n-prime-control')
            from autobridge_manual_host import open_claims
            open_claims()
        assert inspect(db,True)==fp
    print(fp)
"""

def database(mode,expected=""):
    raw=subprocess.check_output(RUNUSER+["/usr/bin/python3","-I","-B","-c",DB_HELPER,mode,expected,RECEIPT],timeout=120)
    if mode=="snapshot":
        fp,raw=raw.split(b"\n",1)
        require(raw.startswith(b"SQLite format 3\x00"),"invalid SQLite snapshot")
        fp=fp.decode("ascii")
        require(len(fp)==64 and all(c in "0123456789abcdef" for c in fp),"invalid claim fingerprint")
        return fp,raw
    fp=raw.decode("ascii").strip()
    require(len(fp)==64 and all(c in "0123456789abcdef" for c in fp),"invalid claim fingerprint")
    return fp

def overlay_probe_code(candidate_hashes=None):
    """Pin explicit module resolution for the isolated pre-install probe.

    The real control stack can prepend its installed /opt source root to
    sys.path while importing dependencies. Path precedence alone therefore
    allows a mixed candidate/installed test. Map the exact reviewed overlay
    origins independently of sys.path, and keep the original origin/symbol
    assertions plus candidate hash checks. Never evict an already loaded
    module: a contaminated import must fail.
    """
    if candidate_hashes is None:
        candidate_hashes={name:pair[1] for name,pair in PAIRS.items()}
    return "expected_candidate_hashes="+repr(candidate_hashes)+"\n"+r"""
import hashlib, importlib, importlib.abc, importlib.util, pathlib, sys
root, control, native, expected_prefix = map(pathlib.Path,sys.argv[1:5])
for dependency in reversed(sys.argv[5:]):sys.path.insert(0,dependency)
assert pathlib.Path(sys.prefix).resolve()==expected_prefix, "interpreter prefix changed"
sys.path.insert(0,str(root))
sys.path.insert(0,str(control))
gateway_names={
    'gateway.run_inbound':native/'run_inbound.py',
    'gateway.session_authority':native/'session_authority.py',
    'gateway.session_automation':native/'session_automation.py',
    'gateway.run_goals':native/'run_goals.py',
}
control_names={
    name:control/(name+'.py') for name in (
        'dispatch_freshness','autobridge_native_ingress','autobridge_manual_host',
        'autobridge_auto_host','autobridge_hermes_route','autobridge_wake',
        'mission_publication_gate')
}
dependencies={
    name:control/(name+'.py') for name in (
        'master_alignment_guard','worklist_context',
        'mission_context_integration','mission_context')
}
origins={**gateway_names,**control_names,**dependencies}
def check_candidates():
    for name,want in expected_candidate_hashes.items():
        assert hashlib.sha256((control/name).read_bytes()).hexdigest()==want, name
def check_origin(name,path):
    module=sys.modules[name]
    assert pathlib.Path(module.__file__).resolve()==path, name
class CandidateFinder(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname in origins:
            return importlib.util.spec_from_file_location(fullname,origins[fullname])
check_candidates()
for name,path in origins.items():
    if name in sys.modules:check_origin(name,path)
sys.meta_path.insert(0,CandidateFinder())
for name,path in {**gateway_names,**control_names}.items():
    importlib.import_module(name)
    check_origin(name,path)
# Also recheck the complete loaded set after all transitive imports.
for name,path in origins.items():
    if name in sys.modules:check_origin(name,path)
assert callable(sys.modules['dispatch_freshness'].stage_pinned)
assert callable(sys.modules['autobridge_manual_host'].manual_consume)
assert callable(sys.modules['autobridge_auto_host'].schedule_tick)
assert callable(sys.modules['gateway.session_authority']._ryz3n_manual_fence)
assert callable(sys.modules['gateway.session_automation']._ryz3n_auto_write_gate)
check_candidates()
print("R05_IMPORT_OK: 11 exact candidate module origins")
"""

@contextlib.contextmanager
def readable_source_overlay():
    """Only for the pinned, root-owned import overlay in /run.

    The legacy qualified helper uses mkdir(mode=0755) for its control/native
    directories, so a private process umask otherwise denies PRIME traversal.
    Explicit mode 0700 on the probe HOME remains private. No journal, database,
    policy or live-source operation belongs inside this context.
    """
    previous=os.umask(0o022)
    try:
        yield
    finally:
        os.umask(previous)

def main(mode):
    require(os.geteuid()==0 and mode in ("--check","--apply"),"root and explicit mode required")
    os.umask(0o077)
    trusted(MAINT); trusted(CTRL)
    slots=[p for p in MAINT.glob("m01-prepared-*") if (p/"journal"/"manifest.json").is_file()]
    require(len(slots)==1,"unique M01 journal required")
    slot=slots[0];journal=slot/"journal";trusted(slot)
    require((slot/"claims-preflight.sqlite3").is_file(),"database rehearsal backup absent")
    trusted(slot/"claims-preflight.sqlite3")
    require(sha((slot/"claims-preflight.sqlite3").read_bytes())=="ccbc948a12d1cf859cc38cc5118c8498e3748ae7d601503f6ee4c89591475083","preflight backup hash differs")
    logs=slot/"m01-install.jsonl"
    require(not os.path.lexists(logs),"prior install attempt; reconcile, never replay")
    locks=[]
    root=support(slot)
    def mod(name):return load("m01_"+name.removesuffix(".py"),root/name)
    tx=mod("deployment_transaction.py");prep=mod("prepare_production_journal.py")
    inspection=mod("inspect_maintenance.py");rehearsal=mod("rehearse_host_transaction.py")
    q=mod("qualify_runtime_boundary.py");restart=mod("rehearse_prime_restart.py")
    native=mod("rehearse_native_drain.py");writer=mod("operational_writer_gate.py")
    adapter=mod("production_host_adapter.py");maintenance=mod("production_maintenance.py")
    installer=mod("install_disabled.py")
    stopped_units=[];attempted=False;safe_restore=True
    fp=None
    def record(state):restart.durable_record(logs,state)
    try:
        # Share the lock of each existing R05/M01 journal, not just this slot.
        for folder in sorted({slot,*[p for p in MAINT.glob("prepared-*") if (p/"journal"/"manifest.json").is_file()]}):
            trusted(folder)
            fd=os.open(folder/"maintenance.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            locks.append(fd);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        prime=pwd.getpwnam("prime");prep.prime_private_group(prime)
        require(all(s=="old" for _,s in journal_check(tx,journal)),"all three originals required")
        require(manual_only(tx) and not os.path.lexists(native.MARKER),"authorization or drain state changed")
        baseline=prep.service_snapshot();service=restart.PrimeService(prep,baseline,inspection)
        peers=q.peer_gate(prep);selection=q.interpreter(service.original_pid)
        directory=prep.gateway_directory(q.GW,prime)
        facts=installer.FACTS
        facts_sha=sha(inspection.read_regular(facts,4_000_000))
        controls={name:want for group,name,_,want in rehearsal.MANIFEST if group=="control"}
        gateway={name:want for group,name,_,want in rehearsal.MANIFEST if group=="gateway"}
        require({name:controls[name] for name in PAIRS}=={n:p[0] for n,p in PAIRS.items()},"original manifest differs")
        def verify_sources():
            require(sha(inspection.read_regular(facts,4_000_000))==facts_sha,"PM generation drift")
            prep.prime_private_group(prime);prep.trusted_path(CTRL)
            require(prep.gateway_directory(q.GW,prime)==directory,"gateway directory changed")
            for name,want in q.DEPENDENCIES.items():
                target=CTRL/name;trusted(target)
                require(inspection.git_blob(inspection.read_regular(target,5_000_000))==want,"control dependency drift: "+name)
            for name,want in inspection.NATIVE.items():
                require(inspection.git_blob(inspection.read_regular(q.GW/name,5_000_000))==want,"native maintenance drift: "+name)
            for group,folder,expected in (("control",CTRL,controls),("gateway",q.GW,gateway)):
                for name,want in expected.items():
                    target=folder/name;raw,meta=tx._regular(target)
                    allowed=PAIRS[name] if group=="control" and name in PAIRS else (want,)
                    required_meta={"uid":0,"gid":0,"mode":0o644} if group=="control" else {"uid":prime.pw_uid,"gid":prime.pw_gid,"mode":0o664}
                    require(raw is not None and sha(raw) in allowed and meta==required_meta,"installed source drift: "+name)
            require(manual_only(tx),"unexpected wake authorization")
            journal_check(tx,journal)
            return True
        def peer_gate():
            with contextlib.redirect_stdout(io.StringIO()):return q.peer_gate(prep)==peers
        def make_drain(pid,ticks):
            return native.NativeDrain(lambda:service.status(pid,ticks),lambda:service.identity(pid,ticks))
        def writer_gate(phase):
            verify_sources();require(peer_gate(),"peer fence drift")
            counts=writer.inventory(service,peers,phase)
            if phase=="stopped":
                require(host.drain.raw is not None and native.read_marker()==host.drain.raw,"owned drain lost")
                data=json.loads(host.drain.raw);stamp=datetime.fromisoformat(data["requested_at"])
                require(data["epoch"]==native.epoch() and -5<=(datetime.now(timezone.utc)-stamp).total_seconds()<1800,"drain ownership expired")
            if phase=="preflight":print("WRITER_GATE_PASS",counts,flush=True)
            return True
        def check_journal(path):
            require(path==journal and all(s=="old" for _,s in journal_check(tx,path)),"journal not original")
        def probe(state):
            verify_sources()
            require(all(s==state for _,s in tx.inspect(journal)),"installed state differs")
            python=selection[0][0];prefix=python.parent.parent.resolve()
            rows=[]
            for group,folder,expected in (("control",CTRL,controls),("gateway",q.GW,gateway)):
                for name,want in expected.items():
                    if group=="control" and name in PAIRS:want=PAIRS[name][state=="new"]
                    rows.append((("gateway." if group=="gateway" else "")+name.removesuffix(".py"),str(folder/name),want))
            base=Path(tempfile.mkdtemp(prefix="m01-import-",dir="/run"))
            base.chmod(0o755)
            home=base/"home";home.mkdir(mode=0o700);os.chown(home,prime.pw_uid,prime.pw_gid)
            try:
                out=q.service_probe(python,base,home,installer.DIRECT_PROBE,[q.GW.parent,CTRL,prefix,home/"pycache",state,json.dumps(rows),*selection[1]])
                require(out.splitlines()[-1:]==[f"R05_INSTALLED_IMPORT_OK {state} {len(rows)}"],"installed import probe refused")
                print(out.splitlines()[-1],flush=True)
            finally:shutil.rmtree(base)
            require(host.exclusive_stopped() if attempted else True,"postimport exclusive gate refused")
            if attempted and state=="new":
                require(fp is not None,"cutover snapshot absent")
                database("migrate",fp);record("schema_migrated_history_preserved")
            elif attempted and fp is not None:database("verify",fp)
            verify_sources()
            return True
        class Host(adapter.ProductionHost):
            def drained_health(self,state):
                if not super().drained_health(state):return False
                return verify_sources() and q.interpreter(self.pid)==selection
        host=Host(service=service,make_drain=make_drain,record=record,journal_check=check_journal,writer_gate=writer_gate,peer_gate=peer_gate,disabled=lambda:manual_only(tx),import_probe=probe)
        verify_sources();database("verify")
        require(probe("old"),"baseline actual imports refused")
        # Reuse the full 11-origin overlay probe with this bounded journal.
        # Only the three hash-pinned candidates differ from the live baseline.
        class Overlay:
            def _load(self,path):
                replacements={r["name"]:new for r,_,_,new in tx._load(path)}
                rows=[]
                for group,folder,expected in (("control",CTRL,controls),("gateway",q.GW,gateway)):
                    for name in expected:
                        target=folder/name;old,_=tx._regular(target)
                        new=replacements[name] if group=="control" and name in replacements else old
                        rows.append(({"name":group+"/"+name},target,old,new))
                return rows
        q.PROBE=overlay_probe_code()
        with readable_source_overlay():
            q.import_gate(Overlay(),journal,selection,prime)
        require(verify_sources() and peer_gate() and service.identity(service.original_pid,service.original_ticks),"preflight changed during isolated import")
        native_status,_=service.status(service.original_pid,service.original_ticks)
        require(native_status["state"]=="running" and native_status["telegram_connected"] and native_status["active_work_count"]==0,"PRIME must be healthy idle")
        print("CANDIDATE_ACTUAL_RUNTIME_OVERLAY=PASS",flush=True)
        # No service side effects in --check. Validate the exact observed
        # activators now; inventory will run with them quiesced on --apply.
        active=[u for u,t in ACTIVATORS.items() if activator_status(prep,service,u,t)]
        print("REVIEWED_ACTIVE_TRIGGERS",active,flush=True)
        if mode=="--check":
            print("STATUS=M01_CUTOVER_CHECK_PASS",flush=True);return
        record("maintenance_started")
        def interrupted(*args):raise RuntimeError("operator interruption")
        signal.signal(signal.SIGINT,interrupted);signal.signal(signal.SIGTERM,interrupted)
        for unit in active:
            require(activator_status(prep,service,unit,ACTIVATORS[unit]),"activator changed before stop")
            stopped_units.append(unit);record("quiesce_requested:"+unit)
            subprocess.run(service.command+["stop",unit],check=True,timeout=60)
            require(not activator_status(prep,service,unit,ACTIVATORS[unit]),"activator still active")
            record("quiesced:"+unit)
        host.preflight(journal)
        class Cutover:
            def inspect(self,path):return tx.inspect(path)
            def apply(self,path):
                nonlocal fp
                require(host.exclusive_stopped(),"cutover boundary failed")
                fp,raw=database("snapshot")
                save(slot/"claims-cutover.sqlite3",raw)
                record("cutover_backup:"+sha(raw))
                require(host.exclusive_stopped(),"postbackup boundary failed")
                return tx.apply(path,guard=host.exclusive_stopped)
            def rollback(self,path):
                return tx.rollback(path,guard=host.exclusive_stopped)
        attempted=True;safe_restore=False
        result=maintenance.install(Cutover(),journal,host)
        print("MAINTENANCE_RESULT",result.state,result.reason,flush=True)
        if result.state in ("installed_disabled","rolled_back","unchanged"):
            want="new" if result.state=="installed_disabled" else "old"
            require(all(s==want for _,s in tx.inspect(journal)) and manual_only(tx) and not os.path.lexists(native.MARKER),"postflight source/policy state differs")
            require(peer_gate() and verify_sources() and database("verify",fp or ""),"postflight boundary refused")
            data,_=host.drain.status()
            require(data["state"]=="running" and data["telegram_connected"],"serving health not confirmed")
            safe_restore=True
        require(result.state=="installed_disabled","not installed; reconcile log")
        record("installed_disabled_postflight")
        print("PRODUCTION_SOURCE_MODIFIED=YES")
        print("AUTOMATIC_WAKE_AUTHORIZED=NO")
    finally:
        if stopped_units and safe_restore:
            restoration_errors=[]
            for unit in reversed(stopped_units):
                try:
                    subprocess.run(service.command+["start",unit],check=True,timeout=60)
                    require(activator_status(prep,service,unit,ACTIVATORS[unit]),"activator restoration refused")
                    record("restored:"+unit)
                except Exception:
                    restoration_errors.append(unit);record("restoration_failed:"+unit)
            print("TRIGGER_RESTORATION="+("FAILED" if restoration_errors else "PASS"),flush=True)
            require(not restoration_errors,"activator restoration needs operator review")
        elif stopped_units:
            print("RECOVERY_REQUIRED: triggers remain quiesced; inspect owned drain and journal",flush=True)
        for fd in reversed(locks):os.close(fd)
    if mode=="--apply":print("STATUS=M01_INSTALLED_DISABLED",flush=True)

if __name__=="__main__":
    try:
        require(len(sys.argv)==2,"usage: install_m01_disabled.py --check|--apply")
        main(sys.argv[1])
    except Exception as exc:
        print("BLOCKED:",type(exc).__name__,str(exc) if isinstance(exc,RuntimeError) else "",file=sys.stderr)
        raise SystemExit(1)
