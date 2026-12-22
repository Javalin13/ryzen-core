"""Read-only format calibration against the already-closed R2-B historical slot.

Not a new qualification, independent authorization, or grant issuer. This
uses an observed historical transcript to exercise the parser; fresh canary
expectations must instead be pinned by the independent reviewer in advance.
No raw payload, route, session, command, argument, or result is emitted.
"""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import sys

import finalize_m01_r2_b as historical
from lux_native_examiner import ReviewedProbe, arguments_sha256, parse, sha, verify_terminal

DB = Path("/home/prime/.hermes/state.db")
NEEDLES = {key: historical.B[key] for key in ("cycle", "base", "blob", "digest")}


def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def identifier(name):
    return name if type(name) is str and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,47}",name) else "<redacted-key>"


def keys(obj):
    return sorted(identifier(k) for k in obj) if type(obj) is dict else []


def locate(obj, needles):
    """Report known-id locations and equality mode, never raw values."""
    result = []
    visited = 0

    def walk(v, path, depth):
        nonlocal visited
        visited += 1
        need(visited <= 1000 and depth <= 16, "payload shape exceeds calibration budget")
        if type(v) is dict:
            for k, item in v.items():
                walk(item, path + "." + identifier(k), depth+1)
        elif type(v) is list:
            for i, item in enumerate(v):
                walk(item, path + "[" + str(i) + "]", depth+1)
        elif type(v) is str:
            for label, expected in needles.items():
                if expected in v:
                    result.append({"identifier":label, "path":path,
                                   "match":"exact" if v==expected else "embedded"})
    walk(obj,"$",0)
    return result


def schema(db, table):
    need(table in ("session_admissions","messages","sessions"), "table not reviewed")
    return [identifier(row[1]) for row in db.execute("PRAGMA table_info("+table+")")]


def calibrate(db):
    need(db.in_transaction and db.execute("PRAGMA query_only").fetchone()==(1,),
         "query-only snapshot required")
    columns = {t:schema(db,t) for t in ("session_admissions","messages","sessions")}
    fields = columns["session_admissions"]
    need(set(("target_session_id","status","owner_epoch","payload_json","payload_digest"))<=set(fields),
         "historical admission fields differ")
    hits = db.execute("""SELECT target_session_id,status,owner_epoch,payload_json,payload_digest
        FROM session_admissions WHERE instr(payload_json,?)>0 LIMIT 2""",(historical.B["cycle"],)).fetchall()
    need(len(hits)==1,"historical R2-B admission not unique")
    sid,status,epoch,raw,digest=hits[0]
    need(status=="terminal" and type(epoch) is int,"historical admission state differs")
    payload=parse(raw)
    native=payload.get("native_text_v1")
    need(type(native) is dict,"native envelope differs")
    # Older pinned historical verifier confirms lineage and the exact R2-B
    # contiguous probe, but command substring checks are not a fresh approval.
    prior=historical.verify_native(db,str(epoch))
    row=db.execute("""SELECT session_id,tool_call_id,content FROM messages
        WHERE id=? AND role='tool'""",(prior["tool_message_id"],)).fetchall()
    need(len(row)==1,"historical tool record differs")
    tool_sid,call_id,raw_result=row[0]
    result=parse(raw_result)
    rows=db.execute("""SELECT tool_calls FROM messages WHERE session_id=? AND role='assistant'
        AND id<? AND instr(tool_calls,?)>0 LIMIT 2""",(tool_sid,prior["tool_message_id"],call_id)).fetchall()
    need(len(rows)==1,"historical originating call differs")
    matched=[x for x in parse(rows[0][0]) if x.get("id")==call_id]
    need(len(matched)==1,"historical originating identity differs")
    args=matched[0]["function"]["arguments"]
    if type(args) is str: args=parse(args)
    arg_digest=arguments_sha256(args)
    # Calibration only: expectations below are recovered from an old,
    # already-known transcript; this is never valid fresh admission authority.
    core="NOT_APPLICABLE_HISTORICAL_OUTPUT_FORMAT"
    output=result["output"]
    if output.splitlines() and output.splitlines()[0]==historical.PROBE[0]:
        review=ReviewedProbe(historical.PROBE[0],prior["command_sha256"],arg_digest,output)
        current=verify_terminal(db,sid,review)
        need(all(current[k]==prior[k] for k in current),"historical proof hash mismatch")
        core="PARSER_COMPATIBILITY_PASS"
    return {
        "schema":columns,
        "native_envelope_keys":keys(native),
        "automation_keys":keys(native.get("automation")),
        "provenance_keys":keys(native.get("provenance")),
        "identifier_locations":locate(payload,NEEDLES),
        "payload_digest_matches_raw_sha256":digest==sha(raw),
        "terminal_result_keys":keys(result),
        "terminal_argument_keys":keys(args),
        "historical_argument_sha256":arg_digest,
        "historical_admission_epoch":epoch,
        "historical_probe_correlated":True,
        "terminal_core":core,
        "production_authorized":False,
    }


def main():
    need(DB.is_file() and not DB.is_symlink(),"unexpected native state path")
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True,timeout=10)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        evidence=calibrate(db)
    # Verify exact historical Git objects using the existing read-only
    # R2-B proof. This does not claim that R2-B is today's current head.
    historical.verify_git()
    evidence["historical_git_objects_verified"]=True
    for key,value in evidence.items():
        print(key+"="+json.dumps(value,separators=(",",":"),sort_keys=True))
    print("EXAMINER_FORMAT_CALIBRATION=PASS")


if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("EXAMINER_FORMAT_CALIBRATION=BLOCKED:"+type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
