"""Read-only exact R2-A native/remote evidence check. No decision or policy write."""
import hashlib
import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

CYCLE="mission-8e256d00f92f4b039e1126d168b2b47c"
BASE="2d28935ff7ee1eac35a331b8099559d0620c9ba0"
BLOB="739caeacc6ff0b3abcacc5a680a0c7bd470ce088"
DIGEST="0951d61a7c08ee9c47b5ea730f19d1fa48913536884fa77dd9ed11d21c16b272"
RECEIPT="e1d31e0902dc215aa83da6f4e373786154c9a7d3"
REPORT="489a2059ba338d5aab511f1d1f4a1fda27357a14636edb3c59cd442307b269de"
CALL_SHA="8e9e7ef4a31ef74abbd519efb06fa6cb357b463d63c32bc591182d1138eaee0b"
COMMAND_SHA="25350d4beb15e461bcfbec23b366c1e4ccdf30d81c6a2b860b70d682fa890cfb"
HOME=Path("/home/prime/.hermes")
REPO="/home/prime/repos/ryzen-core"
PROBE=["M01_R2_A_PROBE_BEGIN","EXECUTION_UID=1001",f"CHECKOUT_HEAD={BASE}",
       f"DIRECTIVE_OBJECT={BLOB}",f"WORKTREE_OBJECT={BLOB}","M01_R2_A_PROBE_END"]

def sha(s):return hashlib.sha256(s.encode("utf-8")).hexdigest()

def verify_native(db):
    n=db.execute("""SELECT target_session_id,status,owner_epoch,payload_json,payload_digest
                    FROM session_admissions WHERE instr(payload_json,?)>0""",(CYCLE,)).fetchall()
    assert len(n)==1
    sid,status,epoch,payload,pd=n[0]
    assert status=="terminal" and epoch==13 and BASE in payload
    envelope=json.loads(payload).get("native_text_v1",{})
    assert "automation" in envelope and "provenance" in envelope
    row=db.execute("""SELECT session_id,tool_call_id,tool_name,content
                    FROM messages WHERE id=12107 AND role='tool'""").fetchone()
    assert row is not None
    tool_sid,call_id,name,content=row
    assert name=="terminal" and call_id
    root=tool_sid;seen=set()
    while root and root not in seen and root!=sid:
        seen.add(root)
        parent=db.execute("SELECT parent_session_id FROM sessions WHERE id=?",(root,)).fetchone()
        root=parent[0] if parent else None
    assert root==sid
    result=json.loads(content)
    assert type(result.get("exit_code")) is int and result["exit_code"]==0
    lines=result["output"].splitlines()
    assert sum(lines[i:i+len(PROBE)]==PROBE for i in range(len(lines)))==1
    calls=db.execute("""SELECT tool_calls FROM messages WHERE session_id=? AND role='assistant'
        AND id<12107 AND instr(tool_calls,?)>0""",(tool_sid,call_id)).fetchall()
    assert len(calls)==1 and sha(calls[0][0])==CALL_SHA
    matches=[o for o in json.loads(calls[0][0]) if o.get("id")==call_id]
    assert len(matches)==1
    f=matches[0]["function"]
    assert f["name"]=="terminal"
    args=f["arguments"];args=json.loads(args) if isinstance(args,str) else args
    command=args["command"]
    assert sha(command)==COMMAND_SHA
    assert all(x in command for x in ("id -u","git rev-parse HEAD","git rev-parse HEAD:TO_PRIME.md","git hash-object TO_PRIME.md"))
    return {"tool_message_id":12107,"admission_epoch":epoch,"admission_payload_sha256":sha(payload),
            "tool_call_sha256":CALL_SHA,"command_sha256":COMMAND_SHA,"tool_result_sha256":sha(content)}

def remote_receipt():
    git=["/usr/bin/git","-C",REPO]
    assert subprocess.check_output(git+["rev-parse",BASE+":TO_PRIME.md"],text=True,timeout=30).strip()==BLOB
    raw=subprocess.check_output(git+["show",RECEIPT+":FROM_PRIME.md"],timeout=30).decode("utf-8")
    heading=f"## MASTER-EXECUTION-RECEIPT {BASE} {CYCLE}"
    assert raw.count(heading)==1
    block=raw.split(heading,1)[1].split("\n## MASTER-EXECUTION-RECEIPT ",1)[0].strip()
    expected=f"Consumed commit: {BASE}\nConsumed TO_PRIME blob: {BLOB}\nDisposition: AMBER\nReport SHA256: {REPORT}\n\n"+"\n".join(PROBE)
    assert block==expected
    return {"cycle":CYCLE,"base":BASE,"blob":BLOB,"digest":DIGEST,"receipt":RECEIPT,"reported_disposition":"AMBER","report_sha256":REPORT}

def main():
    with closing(sqlite3.connect((HOME/"state.db").as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
        evidence=verify_native(db)
    evidence.update(remote_receipt())
    raw=json.dumps(evidence,sort_keys=True,separators=(",",":"))
    print(raw)
    print("A_EVIDENCE_SHA256="+sha(raw))
    print("NATIVE_TERMINAL_CORRELATION=PASS")
    print("CANONICAL_AMBER_RECEIPT_PRESERVED=PASS")

if __name__=="__main__":main()
