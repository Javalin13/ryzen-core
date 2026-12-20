"""Read-only native binding rehearsal; only writes a protected M01 preview.
No publication, automatic admission, live wake policy or new permissions.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
from datetime import datetime, timezone

CONTROL=Path("/opt/ryz3n-prime-control")
MAINT=Path("/var/lib/ryz3n-r05-maintenance")
HOME=Path("/home/prime/.hermes")
PYTHON=HOME/"installs/a98afbf556c9f9a8/environments/35dacd25591449c2885299383baed187/venv/bin/python"
RUNUSER=["/usr/sbin/runuser","-u","prime","--"]
A=("65663d97692dceb652e1a0e5f5b2626525bbe248","7eb331f1fa6f9cfe19f364753c75663769cb263a11ad28204b72f66902a5c732")
B=("8a196350399dbccbaebf603ecad4d31e7356baca","5e216cfa62718ef9dcbffad0d9c762af0d2e9ad253d3fad0e24c3b7f0a1d28c4")
MANUAL="0d36ed9d606827d08c0a34ca2925ecbcaead69f2"
INSTALLED={
    "autobridge_native_ingress.py":"dd6809c19cb3827df36c1e9039870d81e1653ed0c5461e8c866375010926d48b",
    "autobridge_auto_host.py":"5b455cd9a069bfa701d5f69b17620592f36b01d489b26f008f8f6f936a58dda8",
    "autobridge_hermes_route.py":"ecd9710edc613d32a8dc6e495bf171ce833be0fee727efcc29fa084a707ca96e",
}
# Run under PRIME. Identifiers remain on the host; stdout is a private pipe.
BINDING=r"""
import json,os,sqlite3,stat,sys
from pathlib import Path
from contextlib import closing
state=Path(sys.argv[1]);identity=Path(sys.argv[2])
def require(condition,message):
    if not condition:raise RuntimeError(message)
def report(label,value):print(label,value,file=sys.stderr,flush=True)
st=identity.lstat()
require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,'untrusted founder identity file')
founder=identity.read_text().strip()
require(bool(founder) and len(founder)<=128,'invalid founder identity')
st=state.lstat()
require(stat.S_ISREG(st.st_mode) and st.st_uid==os.geteuid(),'untrusted native state DB')
with closing(sqlite3.connect(state.as_uri()+'?mode=ro',uri=True,timeout=10)) as db:
    db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
    runtime=db.execute('SELECT epoch,instance_id FROM runtime_epoch WHERE singleton=1').fetchall()
    require(len(runtime)==1 and type(runtime[0][0]) is int and runtime[0][0]>0
            and isinstance(runtime[0][1],str) and bool(runtime[0][1]),'native runtime epoch unavailable')
    candidates=db.execute('''
SELECT id,session_key,parent_session_id FROM sessions
WHERE CAST(user_id AS TEXT)=? AND CAST(chat_id AS TEXT)=?
  AND lower(source)='telegram' AND lower(chat_type)='dm'
  AND COALESCE(CAST(thread_id AS TEXT),'')=''
  AND ended_at IS NULL AND COALESCE(archived,0)=0
  AND session_key IS NOT NULL AND session_key<>''
''',(founder,founder)).fetchall()
    report('ELIGIBLE_FOUNDER_ROUTE_ROWS',len(candidates))
    require(len(candidates)==1,'unique current Founder DM route required')
    sid,route,parent=candidates[0]
    require(isinstance(sid,str) and bool(sid) and isinstance(route,str) and bool(route),'invalid persisted route')
    # Logical owner can be an ancestor of the current transcript tip.
    # Do not recreate the host's route auth; require corroborating committed
    # native sender provenance and let the runtime bound_route revalidate.
    lineage=[sid]
    for _ in range(128):
        if not parent:break
        require(parent not in lineage,'session lineage loop')
        row=db.execute('SELECT parent_session_id FROM sessions WHERE id=?',(parent,)).fetchone()
        require(row is not None,'session lineage incomplete')
        lineage.append(parent);parent=row[0]
    else:raise RuntimeError('session lineage too deep')
    marks=','.join('?' for _ in lineage)
    matched=db.execute('''
SELECT COUNT(*) FROM session_admissions
WHERE target_session_id IN ('''+marks+''')
  AND json_type(payload_json,'$.native_text_v1.provenance') IS NOT NULL
  AND json_type(payload_json,'$.native_text_v1.automation') IS NULL
  AND CAST(json_extract(payload_json,'$.native_text_v1.source.user_id') AS TEXT)=?
  AND CAST(json_extract(payload_json,'$.native_text_v1.source.chat_id') AS TEXT)=?
  AND lower(json_extract(payload_json,'$.native_text_v1.source.platform'))='telegram'
  AND lower(json_extract(payload_json,'$.native_text_v1.source.chat_type'))='dm'
''',(*lineage,founder,founder)).fetchone()[0]
    report('MATCHING_NATIVE_HUMAN_ENVELOPES',matched)
    require(matched>0,'no correlated committed native Founder envelope')
    print(json.dumps({'route':route,'session':sid,'runtime_epoch':str(runtime[0][0])},separators=(',',':')))
"""

def require(ok,msg):
    if not ok:raise RuntimeError(msg)

def trusted(path):
    require(path.is_absolute() and path.resolve()==path,"noncanonical trusted path")
    for p in (path,*path.parents):
        st=p.lstat()
        require(st.st_uid==0 and not st.st_mode&0o022,"untrusted path: "+p.name)

def live():
    cmd=RUNUSER+["/usr/bin/env","XDG_RUNTIME_DIR=/run/user/1001",
        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus",
        "/usr/bin/systemctl","--user","show","hermes-gateway.service",
        "-p","ActiveState","-p","SubState","-p","MainPID"]
    result=dict(x.split("=",1) for x in subprocess.check_output(cmd,text=True,timeout=20).splitlines() if "=" in x)
    require(result["ActiveState"]=="active" and result["SubState"]=="running","PRIME not serving")
    pid=int(result["MainPID"]);require(pid>1,"invalid PRIME PID")
    proc=Path("/proc")/str(pid)
    require(proc.stat().st_uid==1001,"unexpected PRIME UID")
    ticks=int((proc/"stat").read_text().rsplit(")",1)[1].split()[19])
    # Read as PRIME, not root; status is runtime telemetry.
    raw=subprocess.check_output(RUNUSER+["/usr/bin/cat",str(HOME/"gateway_state.json")],timeout=20)
    s=json.loads(raw)
    stamp=datetime.fromisoformat(s["updated_at"].replace("Z","+00:00"))
    require(s["pid"]==pid and s["start_time"]==ticks and -5<=(datetime.now(timezone.utc)-stamp).total_seconds()<=120,"stale gateway status")
    require(s["gateway_state"]=="running" and s["active_agents"]==0 and s["platforms"]["telegram"]["state"]=="connected","PRIME not idle/connected")
    return pid,ticks

def main():
    require(os.geteuid()==0,"root required")
    os.umask(0o077)
    trusted(CONTROL);trusted(MAINT)
    require(not os.path.lexists(CONTROL/"autowake-canary.json"),"automatic policy already exists")
    require(not os.path.lexists(HOME/".drain_request.json"),"drain already active")
    trusted(CONTROL/"manual_consume.blob")
    require((CONTROL/"manual_consume.blob").read_text().strip()==MANUAL,"manual policy changed")
    for name,want in INSTALLED.items():
        path=CONTROL/name;trusted(path)
        require(hashlib.sha256(path.read_bytes()).hexdigest()==want,"installed source drift: "+name)
    slots=[p for p in MAINT.glob("m01-prepared-*") if (p/"m01-install.jsonl").is_file()]
    require(len(slots)==1,"unique installed M01 journal required")
    slot=slots[0];trusted(slot);trusted(slot/"m01-install.jsonl")
    states=[json.loads(line)["state"] for line in (slot/"m01-install.jsonl").read_text().splitlines()]
    require("installed_disabled_postflight" in states and "recovery_required" not in states,"disabled install unconfirmed")
    before=live()
    def binding():
        raw=subprocess.check_output(RUNUSER+["/usr/bin/python3","-I","-B","-c",BINDING,str(HOME/"state.db"),str(CONTROL/"founder.id")],timeout=30)
        value=json.loads(raw)
        require(set(value)=={"route","session","runtime_epoch"},"invalid binding fields")
        return value
    observed=binding()
    require(binding()==observed and live()==before,"native binding changed while reading")
    # Both route fences are intentionally a restrictive zero-valued condition,
    # NOT a claim that we have inspected the in-memory counters. Native
    # read_policy/bound_route/commit_guard recheck them before admission.
    preview=dict(enabled=True,scope="reviewed-read-only-canary",blob=A[0],
                 **observed,stop_epoch=0,native_epoch=0,qualification=[
                     {"blob":A[0],"active_digest":A[1]},
                     {"blob":B[0],"active_digest":B[1]}],acceptances=[])
    raw=(json.dumps(preview,sort_keys=True,separators=(",",":"))+"\n").encode()
    checker="import sys;sys.path.insert(0,'/opt/ryz3n-prime-control');from autobridge_auto_host import parse_policy;assert parse_policy(sys.stdin.buffer.read()) is not None"
    subprocess.run(RUNUSER+[str(PYTHON),"-I","-B","-c",checker],input=raw,check=True,timeout=30)
    require(not os.path.lexists(CONTROL/"autowake-canary.json") and live()==before,"runtime/authorization changed")
    path=slot/"m01-policy-preview.json"
    with path.open("xb") as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(slot,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
    print("PERSISTED_RUNTIME_BINDING=PASS")
    print("NATIVE_POLICY_PARSER=PASS")
    print("ROUTE_FENCE_EXPECTATION=0 (live gate must confirm)")
    print("PREVIEW_PATH="+str(path))
    print("PREVIEW_SHA256="+hashlib.sha256(raw).hexdigest())
    print("PRODUCTION_POLICY_CREATED=NO")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")
    print("STATUS=M01_POLICY_PREVIEW_PREPARED")

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("BLOCKED:",type(exc).__name__,str(exc) if isinstance(exc,RuntimeError) else "",flush=True)
        raise SystemExit(1)
