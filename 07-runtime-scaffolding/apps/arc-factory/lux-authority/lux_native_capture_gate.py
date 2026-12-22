"""One-shot gate for a future *protected* native qualification runtime.

Review candidate only. No shell, API, scheduler, policy, filesystem grants,
signature, live DB access or installer. The caller must enforce trusted
code/process/data custody, actual native commit identity, and upstream slot
authorization. Same-UID callers can forge inputs; this module does not claim
to authenticate them. A protected central dispatch must deny every other
model tool, including alternative code/file execution paths.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import re
import secrets

from lux_admission_examiner import canonical_digest, native_fingerprint
from lux_admission_examiner import ReviewedAdmission, reviewed_automation_identity, verify_admission_and_terminal
from lux_native_examiner import MAX_JSON, EvidenceRefused, ReviewedProbe, arguments_sha256, need, parse, sha


@dataclass(frozen=True)
class SlotReview:
    plan_id: str
    ordinal: int
    route: str
    cycle: str
    target: str
    epoch: int
    generation: int
    prompt_sha256: str
    source_sha256: str
    provenance_sha256: str
    probe: ReviewedProbe

    def __post_init__(self):
        need(type(self.plan_id) is str and re.fullmatch(r"[a-f0-9]{64}", self.plan_id)
             and type(self.ordinal) is int and self.ordinal in (0, 1)
             and isinstance(self.probe, ReviewedProbe), "exact reviewed slot required")
        self.reviewed_admission("0" * 32, 1)

    def reviewed_admission(self, admission_id, seq):
        return ReviewedAdmission(self.route, self.cycle, self.target,
            admission_id, seq, self.epoch, self.generation, "completed",
            self.prompt_sha256, self.source_sha256, self.provenance_sha256)

    @property
    def binding(self):
        return canonical_digest({
            "protocol": "RYZ3N-NATIVE-CAPTURE-SLOT/2",
            "plan": self.plan_id, "ordinal": self.ordinal, "route": self.route,
            "cycle": self.cycle, "target": self.target, "owner_epoch": self.epoch,
            "generation": self.generation, "prompt_sha256": self.prompt_sha256,
            "source_sha256": self.source_sha256, "provenance_sha256": self.provenance_sha256,
            "marker": self.probe.marker, "command_sha256": self.probe.command_sha256,
            "arguments_sha256": self.probe.arguments_sha256,
            "output_sha256": sha(self.probe.output),
        })


@dataclass(frozen=True)
class NativeTurn:
    """From protected native dispatcher context, NEVER model tool arguments."""
    admission_id: str
    seq: int
    route: str
    cycle: str
    target: str
    session: str
    epoch: int
    generation: int
    delegated: bool


@dataclass(frozen=True)
class Ticket:
    """Exact execution reservation; not a capability or cryptographic proof."""
    binding: str
    call_id: str
    nonce: str = field(repr=False)


@dataclass(frozen=True)
class CapturedProbe:
    """One exact result capture, still requiring persisted native/receipt proof."""
    admission: ReviewedAdmission
    call_id: str
    result_sha256: str
    payload_sha256: str


def _check_payload(slot, admission, payload, fingerprint, request, principal, target, intent):
    identity = reviewed_automation_identity(slot.route, slot.cycle)
    need((request, principal, target, intent) == (
        identity, "automation:" + slot.route, slot.target, "queue"),
        "native request/principal/target/intent differs")
    need(type(payload) is dict and set(payload) == {"text", "native_text_v1"},
         "native direct-route payload required")
    text, native = payload["text"], payload["native_text_v1"]
    need(type(text) is str and text.strip() and len(text) <= 25000
         and sha(text) == admission.prompt_sha256, "reviewed staged prompt differs")
    need(type(native) is dict and set(native) == {
        "source", "route", "timestamp", "event", "provenance", "automation"},
         "native envelope differs")
    need(native["route"] == slot.route
         and native["timestamp"] == "1970-01-01T00:00:00+00:00"
         and native["event"] == {"message_id": identity}
         and native["automation"] == {"identity": identity, "owner": slot.target},
         "native route, event or owner differs")
    need(type(native["source"]) is dict and "message_id" not in native["source"]
         and type(native["provenance"]) is dict
         and canonical_digest(native["source"]) == admission.source_sha256
         and canonical_digest(native["provenance"]) == admission.provenance_sha256,
         "native source/provenance differs")
    need(type(fingerprint) is str
         and fingerprint == native_fingerprint(slot.target, payload, intent),
         "native committed fingerprint differs")


@contextmanager
def _transaction(db):
    need(not db.in_transaction, "standalone durable capture transaction required")
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def initialize(db):
    """Only on a new externally protected capture DB; never Hermes state.db."""
    need(not db.in_transaction, "capture initialization requires idle connection")
    db.execute("PRAGMA synchronous=FULL")
    with _transaction(db):
        db.execute("""CREATE TABLE IF NOT EXISTS native_capture (
            plan_id TEXT NOT NULL, ordinal INTEGER NOT NULL CHECK(ordinal IN (0,1)),
            binding TEXT NOT NULL UNIQUE, cycle TEXT NOT NULL UNIQUE,
            admission_id TEXT NOT NULL UNIQUE, seq INTEGER NOT NULL,
            phase TEXT NOT NULL CHECK(phase IN ('queued','claimed','reserved','captured','refused')),
            call_id TEXT UNIQUE, result_sha256 TEXT, ticket_sha256 TEXT,
            payload_sha256 TEXT NOT NULL, queued_generation INTEGER,
            PRIMARY KEY(plan_id, ordinal))""")
        expected = {"plan_id", "ordinal", "binding", "cycle", "admission_id", "seq",
                    "phase", "call_id", "result_sha256", "ticket_sha256",
                    "payload_sha256", "queued_generation"}
        need({row[1] for row in db.execute("PRAGMA table_info(native_capture)")} == expected,
             "capture schema differs; review-only v2 requires a fresh journal")


def _observe_phase(native_db, slot, record, status):
    """Correlate actual native dataclass-as-dict return with protected DB bytes.

    AdmissionRecord omits payload_digest and raw JSON. Read those from the
    independently held native query-only transaction; never accept a digest
    supplied by the model or reconstructed as a substitute for stored bytes.
    """
    need(isinstance(slot, SlotReview) and type(record) is dict,
         "reviewed slot and actual native record required")
    need(native_db.in_transaction and native_db.execute("PRAGMA query_only").fetchone() == (1,),
         "native query-only snapshot required")
    identity = reviewed_automation_identity(slot.route, slot.cycle)
    rows = native_db.execute("""SELECT seq,admission_id,request_id,principal_id,target_session_id,
        CASE WHEN length(lineage_json)<=? THEN lineage_json END,
        CASE WHEN length(payload_json)<=? THEN payload_json END,
        payload_digest,intent,status,outcome,owner_epoch,generation
        FROM session_admissions WHERE request_id=? ORDER BY seq LIMIT 2""",
        (MAX_JSON, MAX_JSON, identity)).fetchall()
    need(len(rows) == 1, "unique committed native row required")
    seq, aid, request, principal, target, lineage, raw, fingerprint, intent, state, outcome, epoch, generation = rows[0]
    need(state == status and outcome is None and type(epoch) is int and epoch == slot.epoch,
         "native phase/outcome/owner fence differs")
    if status == "started":
        need(type(generation) is int and generation == slot.generation,
             "claimed execution generation differs")
    else:
        need(generation is None or type(generation) is int and 0 <= generation < 2**53,
             "invalid queued generation")
    expected = {"seq": seq, "admission_id": aid, "request_id": request,
                "principal_id": principal, "target_session_id": target, "intent": intent,
                "status": state, "outcome": outcome, "owner_epoch": epoch, "generation": generation}
    need(all(k in record and type(record[k]) is type(v) and record[k] == v
             for k, v in expected.items()), "native committed return differs from native snapshot")
    need(parse(lineage) == [target], "native lineage differs")
    payload = parse(raw)
    need(type(record.get("payload")) is dict
         and canonical_digest(record["payload"]) == canonical_digest(payload),
         "native returned payload differs from stored payload")
    admission = slot.reviewed_admission(aid, seq)
    _check_payload(slot, admission, payload, fingerprint, request, principal, target, intent)
    return admission, sha(raw), generation


def record_enqueued(db, native_db, slot, *, record, created):
    """After native queue commit, before scheduling: bind the new queued row.

    The native INSERT does not assign the final execution generation. Capture
    the actual queued stamp but grant no tool reservation. Exact replay, a
    row already claimed, or any mismatch must fail closed.
    """
    need(created is True, "fresh committed queue admission required")
    admission, payload_sha, queued_generation = _observe_phase(native_db, slot, record, "queued")
    with _transaction(db):
        found = db.execute("""SELECT 1 FROM native_capture
            WHERE (plan_id=? AND ordinal=?) OR cycle=? OR admission_id=?""",
            (slot.plan_id, slot.ordinal, slot.cycle, admission.admission_id)).fetchone()
        need(found is None, "native admission already captured")
        if slot.ordinal == 1:
            previous = db.execute("""SELECT phase FROM native_capture
                WHERE plan_id=? AND ordinal=0""", (slot.plan_id,)).fetchone()
            need(previous == ("captured",), "first capture missing")
            # Necessity only; upstream still verifies prior signed acceptance.
        db.execute("""INSERT INTO native_capture
            (plan_id,ordinal,binding,cycle,admission_id,seq,phase,payload_sha256,queued_generation)
            VALUES(?,?,?,?,?,?,'queued',?,?)""",
            (slot.plan_id, slot.ordinal, slot.binding, slot.cycle, admission.admission_id,
             admission.seq, payload_sha, queued_generation))


def _row(db, slot):
    need(isinstance(slot, SlotReview), "reviewed slot required")
    row = db.execute("""SELECT binding,admission_id,seq,phase,call_id,result_sha256,ticket_sha256,payload_sha256
        FROM native_capture WHERE plan_id=? AND ordinal=?""",
        (slot.plan_id, slot.ordinal)).fetchone()
    need(row is not None and row[0] == slot.binding, "capture slot missing or changed")
    return row


def record_claimed(db, native_db, slot, *, record):
    """After native claim commit and before actual turn: bind execution stamp."""
    admission, payload_sha, _ = _observe_phase(native_db, slot, record, "started")
    with _transaction(db):
        row = _row(db, slot)
        need((row[1], row[2]) == (admission.admission_id, admission.seq)
             and row[3:7] == ("queued", None, None, None)
             and row[7] == payload_sha, "native claim differs from fresh queued capture")
        db.execute("""UPDATE native_capture SET phase='claimed'
            WHERE plan_id=? AND ordinal=?""", (slot.plan_id, slot.ordinal))
    return admission


def check_terminal_request(slot, turn, *, tool_name, args, call_id):
    """Pure scope/argument checks for the protected entry and registry boundary."""
    need(isinstance(slot, SlotReview) and isinstance(turn, NativeTurn),
         "trusted native turn context required")
    need(tool_name == "terminal" and type(args) is dict and set(args) == {"command"}
         and type(args["command"]) is str
         and sha(args["command"]) == slot.probe.command_sha256
         and arguments_sha256(args) == slot.probe.arguments_sha256,
         "only exact reviewed foreground terminal arguments allowed")
    need(type(call_id) is str and 0 < len(call_id) <= 256, "native tool call identity required")
    need(turn.delegated is False and type(turn.seq) is int
         and type(turn.epoch) is int and type(turn.generation) is int
         and (turn.route, turn.cycle, turn.target, turn.session, turn.epoch, turn.generation)
         == (slot.route, slot.cycle, slot.target, slot.target, slot.epoch, slot.generation),
         "native turn context differs or is delegated")


def reserve_terminal(db, slot, turn, *, tool_name, args, call_id):
    """Durably consume the exact foreground probe at protected registry dispatch.

    An exception/crash after reservation consumes the attempt; no reset/retry
    interface exists. The gate grants no OS privileges. Entry checks also run
    before any bridge, connector, alias or middleware side effects.
    """
    check_terminal_request(slot, turn, tool_name=tool_name, args=args, call_id=call_id)
    with _transaction(db):
        row = _row(db, slot)
        need((row[1], row[2]) == (turn.admission_id, turn.seq)
             and row[3:7] == ("claimed", None, None, None), "native admission or phase differs")
        need(db.execute("SELECT 1 FROM native_capture WHERE call_id=?", (call_id,)).fetchone()
             is None, "native call already reserved")
        nonce = secrets.token_hex(32)
        db.execute("""UPDATE native_capture SET phase='reserved',call_id=?,ticket_sha256=?
            WHERE plan_id=? AND ordinal=?""", (call_id, sha(nonce), slot.plan_id, slot.ordinal))
    return Ticket(slot.binding, call_id, nonce)


def capture_terminal(db, slot, ticket, raw_result):
    """Capture one untouched result; an invalid result durably refuses the slot."""
    need(isinstance(slot, SlotReview) and isinstance(ticket, Ticket)
         and ticket.binding == slot.binding and type(ticket.nonce) is str
         and re.fullmatch(r"[a-f0-9]{64}", ticket.nonce), "wrong execution ticket")
    failure = None
    with _transaction(db):
        row = _row(db, slot)
        need(row[3:7] == ("reserved", ticket.call_id, None, sha(ticket.nonce)),
             "wrong or consumed execution ticket")
        try:
            result = parse(raw_result)
            need(type(result) is dict and set(result) == {"output", "exit_code", "error"}
                 and type(result["exit_code"]) is int and result["exit_code"] == 0
                 and result["error"] is None and result["output"] == slot.probe.output,
                 "exact successful terminal result required")
            digest = sha(raw_result)
        except EvidenceRefused as exc:
            failure = exc
            db.execute("""UPDATE native_capture SET phase='refused',ticket_sha256=NULL
                WHERE plan_id=? AND ordinal=?""", (slot.plan_id, slot.ordinal))
        else:
            db.execute("""UPDATE native_capture SET phase='captured',result_sha256=?,ticket_sha256=NULL
                WHERE plan_id=? AND ordinal=?""", (digest, slot.plan_id, slot.ordinal))
    if failure is not None:
        raise failure
    return CapturedProbe(slot.reviewed_admission(row[1], row[2]), ticket.call_id, digest, row[7])


def read_capture(db, slot):
    """Reopen archived capture only; never authorize another operation."""
    row = _row(db, slot)
    need(row[3] == "captured" and type(row[4]) is str and type(row[5]) is str
         and re.fullmatch(r"[a-f0-9]{64}", row[5]) and row[6] is None,
         "complete native capture unavailable")
    return CapturedProbe(slot.reviewed_admission(row[1], row[2]), row[4], row[5], row[7])


def correlate_capture(native_db, slot, captured):
    """Match the independent capture against the CLOSED native read snapshot.

    Read captured from the externally protected journal, not PRIME's report.
    No publication grant, claim update, production decision or signature.
    """
    need(isinstance(slot, SlotReview) and isinstance(captured, CapturedProbe)
         and isinstance(captured.admission, ReviewedAdmission)
         and captured.admission == slot.reviewed_admission(
             captured.admission.admission_id, captured.admission.seq),
         "captured review binding differs")
    native = verify_admission_and_terminal(native_db, captured.admission, slot.probe)
    need(native["tool_result_sha256"] == captured.result_sha256,
         "persisted terminal bytes differ from captured result")
    need(native["admission_payload_sha256"] == captured.payload_sha256,
         "persisted admission bytes differ from queue/claim capture")
    rows = native_db.execute("""SELECT session_id,tool_call_id FROM messages
        WHERE id=? AND role='tool' AND tool_name='terminal' LIMIT 2""",
        (native["tool_message_id"],)).fetchall()
    need(rows == [(slot.target, captured.call_id)], "persisted tool identity differs")
    return native
