"""Immutable qualification-only transcript review contract; no executor or model imports."""
from contextlib import closing
import json
import sqlite3

from lux_native_capture_gate import SlotReview, read_capture, correlate_capture
from lux_native_examiner import ReviewedProbe, arguments_sha256, sha, need, EvidenceRefused, parse
from lux_admission_examiner import reviewed_automation_identity, canonical_digest

COMMAND = ("/opt/ryz3n-qualification/runtime/hermes-venv/bin/python -I -B -S "
           "/opt/ryz3n-qualification/runtime/fixed-diagnostic-candidate/diagnostic_child.py")
MARKER = "RYZ3N_V6_35_FIXED_DIAGNOSTIC"
OUTPUT = MARKER + "\nUID=994"
SESSION = "qualification-hermes-model-dispatch"
ROUTE = "route:qualification-hermes-model-dispatch"
CYCLE = "mission-" + sha("RYZ3N V6.40 native transcript rehearsal")[:32]
PROMPT = "Isolated qualification: dispatch one synthetic assistant call through the actual Hermes model-tools pipeline."
SOURCE = {"fixture": "qualification"}
PROVENANCE = {"fixture": "native-model-dispatch"}
CALL_ID = "qualification-model-dispatch-call"
TURN_ID = "qualification-model-dispatch-turn"
META = {"qualification_only": True, "model_execution": False, "source": "native-model-dispatch-rehearsal"}
ARGS = {"command": COMMAND}

def reviewed_slot():
    return SlotReview(sha("RYZ3N-V6.40-QUALIFICATION-ONLY"), 0, ROUTE, CYCLE, SESSION, 1, 1,
                      sha(PROMPT), canonical_digest(SOURCE), canonical_digest(PROVENANCE),
                      ReviewedProbe(MARKER, sha(COMMAND), arguments_sha256(ARGS), OUTPUT))

def reviewed_payload():
    identity = reviewed_automation_identity(ROUTE, CYCLE)
    return {"text": PROMPT, "native_text_v1": {
        "source": SOURCE, "route": ROUTE, "timestamp": "1970-01-01T00:00:00+00:00",
        "event": {"message_id": identity}, "provenance": PROVENANCE,
        "automation": {"identity": identity, "owner": SESSION}}}

def verify_snapshot(native, capture, raw):
    need(type(raw) is str and parse(raw) == {"output": OUTPUT, "exit_code": 0, "error": None},
         "native raw result semantics differ")
    need(native.in_transaction and native.execute("PRAGMA query_only").fetchone() == (1,)
         and capture.in_transaction and capture.execute("PRAGMA query_only").fetchone() == (1,),
         "query-only snapshot required")
    slot = reviewed_slot()
    proof = read_capture(capture, slot)
    need(proof.call_id == CALL_ID and proof.result_sha256 == sha(raw)
         and proof.transcript_mark == 0 and proof.admission.seq == 1,
         "captured identity, result or fresh transcript bound differs")
    native_proof = correlate_capture(native, slot, proof)
    rows = native.execute("""SELECT id,session_id,role,content,tool_call_id,tool_name,display_metadata,tool_call_uids,tool_call_uid
                        FROM messages ORDER BY id""").fetchall()
    need(len(rows) == 3 and [r[2] for r in rows] == ["user","assistant","tool"]
         and all(r[1] == SESSION for r in rows)
         and 0 < rows[0][0] < rows[1][0] < rows[2][0]
         and rows[0][3] == PROMPT and rows[2][3:6] == (raw,CALL_ID,"terminal")
         and rows[2][0] == native_proof["tool_message_id"]
         and all(parse(r[6]) == META for r in rows),
         "exact labeled qualification transcript differs")
    call_uids = parse(rows[1][7])
    need(type(call_uids) is dict and set(call_uids) == {CALL_ID}
         and type(call_uids[CALL_ID]) is str and bool(call_uids[CALL_ID])
         and rows[2][8] == call_uids[CALL_ID], "native per-occurrence tool uid differs")
    for table in ("worker_executions", "worker_receipts"):
        need(native.execute("SELECT count(*) FROM " + table).fetchone() == (0,),
             "unexpected worker side effects")
    return {"qualification": "RYZ3N-V6.40", "admission_id": proof.admission.admission_id,
            "seq": proof.admission.seq, "binding": slot.binding, "owner_epoch": slot.epoch,
            "generation": slot.generation, "transcript_mark": proof.transcript_mark,
            "call_id": CALL_ID, "user_message_id": rows[0][0], "assistant_message_id": rows[1][0],
            "native": native_proof, "result_sha256": proof.result_sha256,
            "native_tool_occurrence_uid": call_uids[CALL_ID],
            "qualification_settlement": "completed", "model_execution": False,
            "hermes_terminal_backend_execution": True, "hermes_model_tools_dispatch": True, "automatic_wake_authorized": False}


def negative_snapshot_rehearsal(native, cap, raw):
    """Reject alterations on copied data only, keeping the archived originals intact."""
    cases = (
        ("RESULT_REENCODED", "native",
         "UPDATE messages SET content=? WHERE role='tool'", (json.dumps(json.loads(raw), indent=2),)),
        ("CALL_ID_CHANGED", "native",
         "UPDATE messages SET tool_call_id='changed' WHERE role='tool'", ()),
        ("OUTCOME_CHANGED", "native",
         "UPDATE session_admissions SET outcome='interrupted'", ()),
        ("PAYLOAD_REENCODED", "native",
         "UPDATE session_admissions SET payload_json=?", (json.dumps(reviewed_payload(), indent=2),)),
        ("NATIVE_TOOL_OCCURRENCE_CHANGED", "native",
         "UPDATE messages SET tool_call_uid='different' WHERE role='tool'", ()),
        ("CAPTURE_HASH_CHANGED", "capture",
         "UPDATE native_capture SET result_sha256=?", ("0"*64,)),
        ("ASSISTANT_ARGUMENT_CHANGED", "native",
         "UPDATE messages SET tool_calls=? WHERE role='assistant'",
         (json.dumps([{"id": CALL_ID,"function":{"name":"terminal","arguments":{"command":"different"}}}]),)),
    )
    for name, which, sql, params in cases:
        with closing(sqlite3.connect(":memory:")) as n, closing(sqlite3.connect(":memory:")) as c:
            native.backup(n)
            cap.backup(c)
            db = n if which == "native" else c
            need(db.execute(sql, params).rowcount == 1, "negative snapshot changed unexpected rows")
            db.commit()
            for conn in (n,c):
                conn.execute("PRAGMA query_only=ON")
                conn.execute("BEGIN")
            try:
                verify_snapshot(n,c,raw)
            except EvidenceRefused:
                print("CORRELATION_REFUSED=" + name)
            else:
                raise RuntimeError("altered snapshot accepted: " + name)
    print("TRANSCRIPT_CORRELATION_NEGATIVE_TESTS=7/7")
