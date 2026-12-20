"""One-shot Founder-mediated closure of the exact R2-B slot; no new wake."""
import hashlib
import json
import os
import pathlib
import pwd
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import closing

P = pathlib.Path
HOME = P("/home/prime/.hermes")
REPO = "/home/prime/repos/ryzen-core"
CONTROL = P("/opt/ryz3n-prime-control")
SLOT = P("/var/lib/ryz3n-r05-maintenance/m01-r2-adjudication-prepared")
ORIGINAL = SLOT / "m01-r2-adjudicated-policy.json"
FINAL = SLOT / "m01-r2-final-policy.json"
EVIDENCE = SLOT / "m01-r2-b-evidence.json"
TARGET = CONTROL / "autowake-canary.json"
ORIGINAL_SHA = "135651df763feb3416c8a98312dbc9e201d0d35b2244cddd93b2f889d7f77ac3"
PLAN = "9481290042f86a354d0096a4d0d8b0bfb89ee0c1478714038e400a73870da7de"
A_EVIDENCE = "7c6618429a95b45f7c1dd40cb246a7cad33719b220c7408e08accace017ffd30"
A = dict(cycle="mission-8e256d00f92f4b039e1126d168b2b47c",
         base="2d28935ff7ee1eac35a331b8099559d0620c9ba0",
         blob="739caeacc6ff0b3abcacc5a680a0c7bd470ce088",
         digest="0951d61a7c08ee9c47b5ea730f19d1fa48913536884fa77dd9ed11d21c16b272",
         receipt="e1d31e0902dc215aa83da6f4e373786154c9a7d3",
         decision="accepted", evidence_sha256=A_EVIDENCE)
B = dict(cycle="mission-942479fad45b4ff2a6bc195bf8d1a5ec",
         base="846ccd09cafe3f9ccca49b6643c4100ca40c2960",
         blob="eba7ee8b0ae0bc0ffe1624d7d7d587c38035f71d",
         digest="671952d1fb9433d6b2d528ce5914fc818ca4cba4ef82be0e0d5e5658d326909b",
         receipt="d92dbb45f734168e867728135f2f95932423adbe")
REPORT = "a10ba2177cea992e0d3da3bdceaf31fe71ecc3b0cdf89f6493493de3e796fb3c"
FILES = {
    "autobridge_native_ingress.py": "111ca33b1b5ed8b12783a56d30d54621ca25e6fd2fc6e2ec863027b9394fde08",
    "autobridge_auto_host.py": "72a67b858946f352ba78fc13d5c5a3d75947ed06b70d85d4779d7dcc0ee236c2",
    "autobridge_hermes_route.py": "ecd9710edc613d32a8dc6e495bf171ce833be0fee727efcc29fa084a707ca96e",
}
PROBE = ["M01_R2_B_PROBE_BEGIN", "EXECUTION_UID=1001",
         "CHECKOUT_HEAD="+B["base"], "DIRECTIVE_OBJECT="+B["blob"],
         "WORKTREE_OBJECT="+B["blob"]]
PROBE += [f"{h}  {CONTROL/name}" for name,h in FILES.items()]
PROBE += ["M01_R2_B_PROBE_END"]

def require(condition, label):
    if not condition:
        raise RuntimeError(label)

def sha(raw):
    return hashlib.sha256(raw if isinstance(raw,bytes) else raw.encode("utf-8")).hexdigest()

def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":")).encode("utf-8")

def lines(raw):
    return [s.strip() for s in raw.splitlines() if s.strip()]

def ro(path):
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=10)
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    return db

def status():
    with closing(ro(HOME/"ryz3n-autobridge/master-claims.sqlite3")) as db:
        r=db.execute("""SELECT plan_id,b_blob,b_digest,a_evidence,state,reason,b_evidence,b_decision
                         FROM wake_r2_resolution WHERE singleton=1""").fetchone()
        require(r is not None and r[:4]==(PLAN,B["blob"],B["digest"],A_EVIDENCE),"resolution binding differs")
        rows=db.execute("""SELECT s.ordinal,m.cycle,c.admitted_commit,c.admitted_blob,c.digest,
                 c.receipt,c.state,s.disposition,s.current_instruction,s.decision
                 FROM wake_qualification_slots_r2 s JOIN wake_claims c USING(digest)
                 JOIN wake_missions m USING(digest) ORDER BY s.ordinal""").fetchall()
        require(len(rows)==2 and rows[0]==(0,A["cycle"],A["base"],A["blob"],A["digest"],A["receipt"],"receipted","AMBER",1,None),"A history/slot count differs")
        require(rows[1][:5]==(1,B["cycle"],B["base"],B["blob"],B["digest"]),"B identity differs")
        require(db.execute("SELECT COUNT(*) FROM wake_claims WHERE state!='receipted'").fetchone()[0]==(1 if r[4]=="running" else 0),"unexpected outstanding claims")
        require(db.execute("SELECT plan_id,state,reason FROM wake_qualification_r2 WHERE singleton=1").fetchone()==(PLAN,"failed","non_green_or_historical_receipt"),"original R2 history differs")
        require(db.execute("SELECT state,reason FROM wake_qualification WHERE singleton=1").fetchone()==("failed","non_green_or_historical_receipt"),"predecessor history differs")
        if r[4]=="running":
            require(rows[1][5:]==(None,"dispatched",None,None,None),"unexpected pending B state")
        else:
            require(r[4] in ("awaiting_b","complete") and r[5] is None,"resolution refused")
            require(rows[1][5:]==(B["receipt"],"receipted","AMBER",1,None),"B durable current receipt differs")
        return {"state":r[4],"b_evidence":r[6],"b_decision":r[7]}

def verify_native(db,epoch):
    entries=db.execute("""SELECT target_session_id,status,owner_epoch,payload_json
                        FROM session_admissions WHERE instr(payload_json,?)>0""",(B["cycle"],)).fetchall()
    require(len(entries)==1,"B admission not unique")
    sid,state,owner_epoch,payload=entries[0]
    envelope=json.loads(payload).get("native_text_v1",{})
    require(state=="terminal" and str(owner_epoch)==epoch and B["base"] in payload
            and "automation" in envelope and "provenance" in envelope,"B native admission differs")
    rows=db.execute("""SELECT id,session_id,tool_call_id,tool_name,content FROM messages
                    WHERE role='tool' AND instr(content,'M01_R2_B_PROBE_BEGIN')>0
                    AND instr(content,'M01_R2_B_PROBE_END')>0""").fetchall()
    matches=[]
    for msg,tool_sid,call_id,name,content in rows:
        try:
            result=json.loads(content)
            output=lines(result["output"])
        except (ValueError,TypeError,KeyError,AttributeError):
            continue
        if name=="terminal" and call_id and type(result.get("exit_code")) is int and result["exit_code"]==0:
            # Exact contiguous probe, with exactly one occurrence of each marker.
            if (output.count(PROBE[0])==output.count(PROBE[-1])==1
                    and sum(output[i:i+len(PROBE)]==PROBE for i in range(len(output)))==1):
                matches.append((msg,tool_sid,call_id,content))
    require(len(matches)==1,"exact successful B terminal probe not unique")
    msg,tool_sid,call_id,content=matches[0]
    root=tool_sid; seen=set()
    while root and root not in seen and root!=sid:
        seen.add(root)
        row=db.execute("SELECT parent_session_id FROM sessions WHERE id=?",(root,)).fetchone()
        root=row[0] if row else None
    require(root==sid,"B tool session lineage differs")
    calls=db.execute("""SELECT tool_calls FROM messages WHERE session_id=? AND role='assistant'
                       AND id<? AND instr(tool_calls,?)>0""",(tool_sid,msg,call_id)).fetchall()
    require(len(calls)==1,"B originating assistant call not unique")
    call_raw=calls[0][0]
    call=[o for o in json.loads(call_raw) if o.get("id")==call_id]
    require(len(call)==1 and call[0]["function"]["name"]=="terminal","B tool call differs")
    args=call[0]["function"]["arguments"]
    args=json.loads(args) if isinstance(args,str) else args
    command=args["command"]
    required=("id -u","git rev-parse HEAD","git rev-parse HEAD:TO_PRIME.md","git hash-object TO_PRIME.md","sha256sum",*map(str,(CONTROL/name for name in FILES)))
    require(isinstance(command,str) and all(x in command for x in required),"B observed command missing required probes")
    return dict(tool_message_id=msg,admission_epoch=owner_epoch,admission_payload_sha256=sha(payload),
                tool_call_sha256=sha(call_raw),command_sha256=sha(command),tool_result_sha256=sha(content))

def verify_git():
    def git(*args):
        return subprocess.check_output(["/usr/bin/git","-C",REPO,*args],timeout=30)
    require(git("rev-parse",B["base"]+":TO_PRIME.md").decode().strip()==B["blob"],"B Git directive differs")
    require(git("rev-parse",B["receipt"]+":FROM_PRIME.md").decode().strip()=="41b91c0d8736b97395d50a2ec95dc7bcbba0d767","B remote receipt blob differs")
    git("merge-base","--is-ancestor",B["base"],B["receipt"])
    raw=git("show",B["receipt"]+":FROM_PRIME.md").decode("utf-8")
    heading=f"## MASTER-EXECUTION-RECEIPT {B['base']} {B['cycle']}"
    require(raw.count(heading)==1,"B receipt heading not unique")
    block=raw.split(heading,1)[1].split("\n## MASTER-EXECUTION-RECEIPT ",1)[0]
    want=["Consumed commit: "+B["base"],"Consumed TO_PRIME blob: "+B["blob"],
          "Disposition: AMBER","Report SHA256: "+REPORT,*PROBE]
    require(lines(block)==want,"B canonical receipt contents differ")

def proof(epoch):
    require(status()["state"] in ("awaiting_b","complete"),"B receipt not reconciled")
    with closing(ro(HOME/"state.db")) as db:
        evidence=verify_native(db,epoch)
    verify_git()
    return dict(**B,reported_disposition="AMBER",report_sha256=REPORT,**evidence)

def trusted(path,kind="file"):
    for p in (path,*path.parents):
        st=p.lstat()
        expected=stat.S_ISDIR if p!=path or kind=="dir" else stat.S_ISREG
        require(expected(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,"untrusted "+p.name)

def read_trusted(path):
    trusted(path)
    return path.read_bytes()

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def archive(path,raw):
    if os.path.lexists(path):
        require(read_trusted(path)==raw,"archive already differs: "+path.name)
        return
    with path.open("xb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    sync_dir(path.parent)

def main():
    require(os.geteuid()==0,"root operator required")
    os.umask(0o077)
    prime=pwd.getpwnam("prime")
    require(prime.pw_uid==1001,"unexpected PRIME UID")
    trusted(CONTROL,"dir");trusted(SLOT,"dir")
    raw=read_trusted(ORIGINAL)
    require(sha(raw)==ORIGINAL_SHA,"armed policy archive digest differs")
    policy=json.loads(raw)
    require(policy["enabled"] is True and policy["acceptances"]==[]
            and policy["amended_b"]=={"blob":B["blob"],"active_digest":B["digest"]}
            and policy["adjudications"]==[A],"prior authorization differs")
    for name,digest in FILES.items():
        require(sha(read_trusted(CONTROL/name))==digest,"installed source differs: "+name)
    source=read_trusted(P(__file__).absolute())
    runuser=["/usr/sbin/runuser","-u","prime","--","/usr/bin/python3","-I","-B","-"]
    def child(*args):
        return json.loads(subprocess.check_output(runuser+list(args),input=source,timeout=60))
    deadline=time.monotonic()+120
    while True:
        st=child("--status")
        if st["state"]!="running":break
        require(os.path.lexists(TARGET) and read_trusted(TARGET)==raw,"pending policy differs")
        require(time.monotonic()<deadline,"receipt reconciliation still pending; no policy modified")
        time.sleep(5)
    evidence=child("--proof",policy["runtime_epoch"])
    expected=dict(**B,reported_disposition="AMBER",report_sha256=REPORT)
    require(all(evidence.get(k)==v for k,v in expected.items()),"evidence identity differs")
    require(str(evidence["admission_epoch"])==policy["runtime_epoch"] and type(evidence["tool_message_id"]) is int,"evidence admission differs")
    for key in ("admission_payload_sha256","tool_call_sha256","command_sha256","tool_result_sha256"):
        require(re.fullmatch("[0-9a-f]{64}",evidence[key]) is not None,"evidence hash invalid")
    encoded=encode(evidence); digest=sha(encoded)
    decision=dict(**B,decision="accepted",evidence_sha256=digest)
    policy["adjudications"].append(decision)
    final=encode(policy)+b"\n"
    print("B_NATIVE_TOOL_MESSAGE_ID="+str(evidence["tool_message_id"]),flush=True)
    print("B_EVIDENCE_SHA256="+digest,flush=True)
    print("NATIVE_TERMINAL_CORRELATION=PASS",flush=True)
    print("CANONICAL_AMBER_RECEIPT_PRESERVED=PASS",flush=True)
    if os.path.lexists(TARGET):
        current=read_trusted(TARGET)
        require(current in (raw,final),"active policy differs")
    else:
        current=None
        require(st=={"state":"complete","b_evidence":digest,"b_decision":"accepted"},"policy absent before durable completion; will not rearm")
    # Keep a root-only evidence/approval archive; never edit claims directly.
    archive(EVIDENCE,encoded)
    archive(FINAL,final)
    if current==raw and st["state"]=="awaiting_b":
        parser=("import sys;sys.path.insert(0,'/opt/ryz3n-prime-control');"
                "from autobridge_auto_host import parse_policy;"
                "p=parse_policy(sys.stdin.buffer.read());"
                "assert len(p.adjudications)==2 and p.qualification.identity=="+repr(PLAN))
        subprocess.run(["/usr/sbin/runuser","-u","prime","--","/usr/bin/python3","-I","-B","-c",parser],input=final,check=True,timeout=30)
        fd,tmp=tempfile.mkstemp(prefix=".m01-r2-close-",dir=CONTROL)
        try:
            with os.fdopen(fd,"wb") as f:
                os.fchown(f.fileno(),0,prime.pw_gid);os.fchmod(f.fileno(),0o640)
                f.write(final);f.flush();os.fsync(f.fileno())
            require(read_trusted(TARGET)==raw and child("--status")==st,"policy or resolution changed before acceptance")
            os.replace(tmp,TARGET);sync_dir(CONTROL)
        finally:
            if os.path.lexists(tmp):os.unlink(tmp)
        print("B_INDEPENDENT_DECISION_DELIVERED=YES",flush=True)
    elif current==raw:
        raise RuntimeError("completion already recorded with original policy; inspect")
    deadline=time.monotonic()+150
    while True:
        now=child("--status")
        if now["state"]=="complete":
            require(now=={"state":"complete","b_evidence":digest,"b_decision":"accepted"},"durable B decision differs")
            break
        require(now=={"state":"awaiting_b","b_evidence":None,"b_decision":None},"unexpected resolution while awaiting B decision")
        if time.monotonic()>=deadline:
            print("STATUS=M01_R2_B_DECISION_PENDING; rerun identical finalizer; do not rearm",flush=True)
            return
        time.sleep(5)
    require(read_trusted(FINAL)==final and read_trusted(EVIDENCE)==encoded,"final archive differs")
    if os.path.lexists(TARGET):
        require(read_trusted(TARGET)==final,"active policy changed; refusing removal")
        TARGET.unlink();sync_dir(CONTROL)
    require(not os.path.lexists(TARGET),"policy remains present")
    print("INDEPENDENT_A_DECISION=ACCEPTED")
    print("INDEPENDENT_B_DECISION=ACCEPTED")
    print("HISTORICAL_AMBER_RECEIPTS_PRESERVED=YES")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")
    print("STATUS=M01_R2_QUALIFICATION_COMPLETE")

if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="--status":
        require(os.geteuid()==1001,"PRIME read-only status required")
        print(json.dumps(status()))
    elif len(sys.argv)==3 and sys.argv[1]=="--proof":
        require(os.geteuid()==1001,"PRIME read-only proof required")
        print(json.dumps(proof(sys.argv[2])))
    elif len(sys.argv)==1:
        main()
    else:
        raise SystemExit("invalid command")
