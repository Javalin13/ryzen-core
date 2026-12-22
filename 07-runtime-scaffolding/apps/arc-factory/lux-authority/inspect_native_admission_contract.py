"""Read-only source/format discovery for the installed Hermes admission digest.

No installed runtime module is imported or executed. No raw persisted
payload, route, principal, session, command, credential or digest is printed.
The static source snippets are review material, not proof of deployed trust.
"""
from pathlib import Path
from contextlib import closing
import ast
import hashlib
import json
import re
import sqlite3

ROOT=Path("/home/prime/.hermes/hermes-agent")
DB=Path("/home/prime/.hermes/state.db")
CYCLE="mission-942479fad45b4ff2a6bc195bf8d1a5ec"


def relation(value):
    """Report only the relation to the known public historical cycle."""
    if type(value) is not str: return "non-string"
    if value==CYCLE: return "exact-cycle"
    if CYCLE in value:
        for separator in (":","/","-","_"):
            if value=="ryz3n-autowake"+separator+CYCLE:
                return "ryz3n-autowake"+separator+"<cycle>"
        return "cycle-embedded-other-format"
    return "does-not-contain-cycle"


def digest_candidates(raw,payload,stored):
    """Diagnostic comparison only; never choose a trust algorithm by guessing."""
    matches=[]
    for sorted_keys in (True,False):
        for compact in (True,False):
            for ascii_only in (True,False):
                args={"sort_keys":sorted_keys,"ensure_ascii":ascii_only}
                if compact:args["separators"]=(",",":")
                serial=json.dumps(payload,**args)
                if hashlib.sha256(serial.encode("utf-8")).hexdigest()==stored:
                    matches.append({"sort_keys":sorted_keys,"compact":compact,"ensure_ascii":ascii_only})
    return {"raw_sha256_matches":hashlib.sha256(raw.encode("utf-8")).hexdigest()==stored,
            "json_sha256_matches":matches}


def historical_metadata():
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True,timeout=10)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        rows=db.execute("""SELECT request_id,admission_id,payload_json,payload_digest,intent,
                    status,owner_epoch,generation,lineage_json
                    FROM session_admissions WHERE instr(payload_json,?)>0 LIMIT 2""",(CYCLE,)).fetchall()
        if len(rows)!=1: raise RuntimeError("historical admission ambiguous")
        request_id,admission_id,raw,stored,intent,status,epoch,generation,lineage_raw=rows[0]
        payload=json.loads(raw);native=payload["native_text_v1"]
        automation=native["automation"];event=native["event"]
        lineage=json.loads(lineage_raw) if type(lineage_raw) is str else None
        return {"request_id_relation":relation(request_id),
                "admission_id_relation":relation(admission_id),
                "automation_identity_relation":relation(automation.get("identity")),
                "automation_owner_is_ryz3n_autowake":automation.get("owner")=="ryz3n-autowake",
                "event_message_id_relation":relation(event.get("message_id")),
                "intent":intent if intent in ("interactive","automation","deliver","execute","dispatch","wake","message","run","session") else "other",
                "terminal_status":status=="terminal",
                "owner_epoch":epoch if type(epoch) is int else "non-integer",
                "generation":generation if type(generation) is int else "non-integer",
                "lineage_kind":type(lineage).__name__,
                "digest_diagnostics":digest_candidates(raw,payload,stored)}


def relevant_source():
    if not ROOT.is_dir():raise RuntimeError("Hermes source directory unavailable")
    paths=list(ROOT.glob("*.py"))+list((ROOT/"gateway").rglob("*.py"))
    paths=[p for p in paths if not p.is_symlink() and "tests" not in p.parts
           and "__pycache__" not in p.parts and p.stat().st_size<=2*1024*1024]
    hits=[]
    for p in sorted(set(paths)):
        text=p.read_text(encoding="utf-8")
        if "payload_digest" not in text and "def admit_route_wake" not in text:continue
        try: tree=ast.parse(text)
        except SyntaxError:continue
        lines=text.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
            local=lines[node.lineno-1:node.end_lineno]
            if node.name=="admit_route_wake":
                pattern=r"\b(request_id|automation_identity|automation_owner|payload_digest|admit|principal_id|generation)\b"
            elif "digest" in node.name and ("payload" in node.name or "admission" in node.name):
                pattern=r"\b(def|return|sha256|hexdigest|dumps|payload_digest|payload_json|canonical)\b"
            elif any(re.search(r"\bpayload_digest\s*=",line) for line in local):
                pattern=r"\b(payload_digest|sha256|hexdigest|canonical|payload_json)\b"
            else:continue
            picked=set()
            for i,line in enumerate(local):
                if re.search(pattern,line):
                    picked.update(range(max(0,i-1),min(len(local),i+2)))
            if not picked:continue
            values=[]
            for i in sorted(picked):
                line=local[i]
                if re.search(r"(?i)password|credential|secret|access_token|api_key",line):continue
                values.append({"line":node.lineno+i,"source":line[:240]})
            if values:
                hits.append({"file":str(p.relative_to(ROOT)),"function":node.name,"lines":values[:45]})
    return sorted(hits,key=lambda item:(0 if "digest" in item["function"] else 1 if item["function"]=="admit_route_wake" else 2,item["file"],item["function"]))[:20]


if __name__=="__main__":
    print("HISTORICAL_METADATA="+json.dumps(historical_metadata(),sort_keys=True,separators=(",",":")))
    for item in relevant_source():
        print("SOURCE_REVIEW="+json.dumps(item,separators=(",",":")))
    print("ADMISSION_CONTRACT_INSPECTION=READ_ONLY")
