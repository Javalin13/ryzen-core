"""Read-only historical R2-B admission and terminal fingerprint calibration.

Uses observed historical expected values solely for parser compatibility;
this cannot satisfy independently pinned fresh admission expectations or
independent evidence custody. Never issues a grant or authorizes production.
"""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

import finalize_m01_r2_b as historical
from autobridge_native_ingress import PinnedMission
from lux_admission_examiner import (ReviewedAdmission, canonical_digest,
    native_fingerprint, reviewed_automation_identity, verify_admission,
    verify_admission_and_terminal)
from lux_native_examiner import EvidenceRefused, ReviewedProbe, arguments_sha256, need, parse, sha
from lux_receipt_examiner import git_blob, verify_report_block

DB=Path("/home/prime/.hermes/state.db")


def historical_expectation(db,cycle):
    """Historical-only lookup; the strict examiner later queries exact request."""
    rows=db.execute("""SELECT seq,admission_id,request_id,principal_id,target_session_id,
        lineage_json,payload_json,payload_digest,intent,status,outcome,owner_epoch,generation
        FROM session_admissions WHERE instr(payload_json,?)>0 LIMIT 2""",(cycle,)).fetchall()
    need(len(rows)==1,"historical admission ambiguous")
    seq,aid,request,principal,target,lineage,raw,digest,intent,status,outcome,epoch,generation=rows[0]
    payload=parse(raw)
    native=payload["native_text_v1"]
    identity=parse(native["automation"]["identity"])
    need(type(identity) is list and len(identity)==3 and identity[0]=="ryz3n-autowake"
         and identity[2]==cycle,"historical identity fields differ")
    route=identity[1]
    expected=reviewed_automation_identity(route,cycle)
    match=native_fingerprint(target,payload,intent)==digest
    summary={"historical_fingerprint_matches":match,
        "request_equals_exact_identity":request==expected,
        "event_equals_exact_identity":native["event"]=={"message_id":expected},
        "principal_matches_native_route":principal=="automation:"+route,
        "owner_matches_target":native["automation"].get("owner")==target,
        "lineage_is_singleton_target":parse(lineage)==[target],
        "intent_is_queue":intent=="queue","status_is_terminal":status=="terminal",
        "outcome_token":outcome if type(outcome) is str and re.fullmatch(r"[a-z_]{1,40}",outcome) else "other",
        "owner_epoch":epoch,"generation":generation,"production_authorized":False}
    need(match,"historical native fingerprint differs")
    review=ReviewedAdmission(route,cycle,target,aid,seq,epoch,generation,outcome,
             sha(payload["text"]),canonical_digest(native["source"]),
             canonical_digest(native["provenance"]))
    return review,summary


def historical_terminal_review(db,review):
    # Old pinned proof identifies the known successful R2-B terminal record;
    # expected exact output/argument hashes derived below are calibration-only.
    prior=historical.verify_native(db,str(review.owner_epoch))
    rows=db.execute("""SELECT session_id,tool_call_id,content FROM messages
        WHERE id=? AND role='tool' LIMIT 2""",(prior["tool_message_id"],)).fetchall()
    need(len(rows)==1,"historical tool record differs")
    sid,call_id,raw_result=rows[0]
    result=parse(raw_result)
    rows=db.execute("""SELECT tool_calls FROM messages WHERE session_id=? AND role='assistant'
        AND id<? AND instr(tool_calls,?)>0 LIMIT 2""",(sid,prior["tool_message_id"],call_id)).fetchall()
    need(len(rows)==1,"historical originating call differs")
    matches=[item for item in parse(rows[0][0]) if item.get("id")==call_id]
    need(len(matches)==1,"historical call identity differs")
    args=matches[0]["function"]["arguments"]
    if type(args) is str:args=parse(args)
    probe=ReviewedProbe(historical.PROBE[0],prior["command_sha256"],
                        arguments_sha256(args),result["output"])
    return probe,prior


def main():
    need(DB.is_file() and not DB.is_symlink(),"unexpected native state path")
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True,timeout=10)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        expected,summary=historical_expectation(db,historical.B["cycle"])
        print("ADMISSION_FORMAT="+json.dumps(summary,sort_keys=True,separators=(",",":")),flush=True)
        proof=verify_admission(db,expected)
        print("HISTORICAL_NATIVE_FINGERPRINT=PASS",flush=True)
        probe,prior=historical_terminal_review(db,expected)
        native=verify_admission_and_terminal(db,expected,probe)
        need(all(native[k]==prior[k] for k in native),"historical combined proof differs")
        need(native["admission_payload_sha256"]==proof.admission_payload_sha256,
             "historical admission snapshot differs")
        print("HISTORICAL_ADMISSION_TERMINAL_SAME_SNAPSHOT=PASS",flush=True)
    # Exact old Git object, independently checked against the pinned report;
    # remains historical AMBER, never the current GREEN qualification.
    historical.verify_git()
    raw=subprocess.check_output(["/usr/bin/git","-C",historical.REPO,"show",
        historical.B["receipt"]+":FROM_PRIME.md"],timeout=30)
    need(git_blob(raw)=="41b91c0d8736b97395d50a2ec95dc7bcbba0d767","historical Git object differs")
    m=PinnedMission(historical.B["digest"],historical.B["base"],historical.B["blob"],historical.B["cycle"])
    body="\n".join(historical.PROBE[:5]+[""]+historical.PROBE[5:])
    need(verify_report_block(raw,mission=m,disposition="AMBER",expected_body=body)==historical.REPORT,
         "historical canonical report digest differs")
    print("HISTORICAL_CANONICAL_RECEIPT_BYTES=PASS")
    print("HISTORICAL_AMBER_IS_NOT_GREEN=PASS")
    print("LIVE_INDEPENDENT_EVIDENCE_CUSTODY=UNQUALIFIED")
    print("PRODUCTION_AUTHORIZED=NO")
    print("FINGERPRINT_COMPATIBILITY_CALIBRATION=PASS")


if __name__=="__main__":
    try:main()
    except EvidenceRefused as exc:
        # All refusal messages in the proof core are fixed, non-user values.
        print("FINGERPRINT_COMPATIBILITY_CALIBRATION=BLOCKED:"+str(exc),file=sys.stderr)
        raise SystemExit(1)
    except Exception as exc:
        print("FINGERPRINT_COMPATIBILITY_CALIBRATION=BLOCKED:"+type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
