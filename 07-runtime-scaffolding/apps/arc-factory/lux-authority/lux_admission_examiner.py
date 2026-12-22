"""Read-only native admission evidence core; no authority or execution.

Contract from Founder-provided installed Hermes source, 2026-12-22:
gateway/session_automation.py, persistence/authority/vocabulary.py and
persistence/sqlite/authority/_admission_store.py. Expected admission stamp,
route, owner, prompt and source/provenance hashes must originate from
independent trusted capture, never the record under examination.

A same-UID mutable ledger is not independent proof of execution. This
library cannot establish evidence custody, live authority, receipt
freshness, grant issuance, or production commissioning.
"""
from dataclasses import dataclass
import hashlib
import json
import re

from lux_native_examiner import MAX_JSON, need, parse, sha, verify_terminal


def reviewed_automation_identity(route_key, cycle):
    need(type(route_key) is str and 0 < len(route_key) <= 1024,
         "reviewed route key required")
    need(type(cycle) is str and re.fullmatch(r"mission-[a-f0-9]{32}",cycle) is not None,
         "exact reviewed cycle required")
    return json.dumps(["ryz3n-autowake",route_key,cycle],separators=(",",":"))


def verify_automation_identity(raw_payload, *, route_key, cycle):
    """Match the exact installed producer identity; emit only its digest."""
    payload=parse(raw_payload)
    need(type(payload) is dict,"invalid admission payload")
    native=payload.get("native_text_v1")
    need(type(native) is dict,"native envelope required")
    automation=native.get("automation")
    need(type(automation) is dict,"native automation identity required")
    expected=reviewed_automation_identity(route_key,cycle)
    need(type(automation.get("identity")) is str and automation["identity"]==expected,
         "native automation identity differs")
    return sha(expected)


def canonical_digest(value):
    """Exact Hermes vocabulary.admission_fingerprint serialization."""
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8",errors="surrogatepass")).hexdigest()


def retry_input(payload):
    """Mirror the observed writer's removal of only surface_v1.client."""
    surface=payload.get("surface_v1") if isinstance(payload,dict) else None
    if not isinstance(surface,dict) or "client" not in surface:
        return payload
    rest={key:value for key,value in surface.items() if key!="client"}
    return {key:value for key,value in payload.items() if key!="surface_v1"} | (
        {"surface_v1":rest} if rest else {})


def native_fingerprint(target_session_id, payload, intent):
    """Exact native target/input/intent fingerprint; no raw JSON shortcut."""
    need(type(target_session_id) is str and bool(target_session_id),"canonical target required")
    need(intent in ("queue","steer","redirect"),"invalid native intent")
    return canonical_digest({"target":target_session_id,
        "payload":{"input":retry_input(payload),"intent":intent}})


@dataclass(frozen=True)
class ReviewedAdmission:
    """Trusted expected values, including a separately captured admission stamp.

    The expected terminal outcome must be independently reviewed for this
    canary scope; merely observing 'terminal' is not a success criterion.
    """
    route_key: str
    cycle: str
    target_session_id: str
    admission_id: str
    seq: int
    owner_epoch: int
    generation: int
    expected_outcome: str
    prompt_sha256: str
    source_sha256: str
    provenance_sha256: str

    def __post_init__(self):
        reviewed_automation_identity(self.route_key,self.cycle)
        need(type(self.target_session_id) is str and 0<len(self.target_session_id)<=256,
             "reviewed target session required")
        need(type(self.admission_id) is str and re.fullmatch(r"[a-f0-9]{32}",self.admission_id) is not None,
             "independently captured native admission ID required")
        need(all(type(v) is int and 0<v<2**53 for v in (self.seq,self.owner_epoch))
             and type(self.generation) is int and 0<=self.generation<2**53,
             "reviewed sequence or runtime fence differs")
        need(type(self.expected_outcome) is str and 0<len(self.expected_outcome)<=256,
             "reviewed terminal outcome required")
        need(all(type(v) is str and re.fullmatch(r"[a-f0-9]{64}",v) is not None
                 for v in (self.prompt_sha256,self.source_sha256,self.provenance_sha256)),
             "trusted prompt/source/provenance hashes required")


@dataclass(frozen=True)
class VerifiedAdmission:
    """Internal proof; never export the raw target session identifier."""
    target_session_id: str
    admission_payload_sha256: str
    fingerprint: str


def verify_admission(db, reviewed):
    """Verify one closed, exact native route wake in a query-only snapshot.

    Matches the observed direct-route constructor (no producer metadata or
    local/detached fallback). The writer's digest excludes a surface client
    stamp, but the reviewed native scope permits only its exact two-key
    payload, so unexpected fields are refused even if the digest matches.
    """
    need(isinstance(reviewed,ReviewedAdmission),"trusted admission review required")
    need(db.in_transaction and db.execute("PRAGMA query_only").fetchone()==(1,),
         "query-only snapshot required")
    identity=reviewed_automation_identity(reviewed.route_key,reviewed.cycle)
    rows=db.execute("""SELECT seq,admission_id,request_id,principal_id,target_session_id,
        CASE WHEN length(lineage_json)<=? THEN lineage_json END,
        CASE WHEN length(payload_json)<=? THEN payload_json END,
        payload_digest,intent,status,outcome,owner_epoch,generation
        FROM session_admissions WHERE request_id=? ORDER BY seq LIMIT 2""",
        (MAX_JSON,MAX_JSON,identity)).fetchall()
    need(len(rows)==1,"exact native request missing or ambiguous")
    seq,aid,request,principal,target,lineage_raw,raw,digest,intent,status,outcome,epoch,generation=rows[0]
    need((seq,aid,request,principal,target)==(reviewed.seq,reviewed.admission_id,identity,
                    "automation:"+reviewed.route_key,reviewed.target_session_id),
         "native admission stamp, principal or target differs")
    need((intent,status,outcome,epoch,generation)==("queue","terminal",reviewed.expected_outcome,
                    reviewed.owner_epoch,reviewed.generation),
         "native intent, terminal outcome or generation differs")
    need(parse(lineage_raw)==[target],"native admission lineage differs")
    payload=parse(raw)
    need(type(payload) is dict and set(payload)=={"text","native_text_v1"},
         "native direct-route payload fields differ")
    text=payload["text"]
    need(type(text) is str and text.strip() and len(text)<=25000
         and sha(text)==reviewed.prompt_sha256,"reviewed staged prompt differs")
    native=payload["native_text_v1"]
    need(type(native) is dict and set(native)=={"source","route","timestamp","event","provenance","automation"},
         "native envelope fields differ")
    need(native["route"]==reviewed.route_key and native["timestamp"]=="1970-01-01T00:00:00+00:00"
         and native["event"]=={"message_id":identity}
         and native["automation"]=={"identity":identity,"owner":target},
         "native route, timestamp, event or owner binding differs")
    need(type(native["source"]) is dict and "message_id" not in native["source"]
         and type(native["provenance"]) is dict
         and canonical_digest(native["source"])==reviewed.source_sha256
         and canonical_digest(native["provenance"])==reviewed.provenance_sha256,
         "trusted native source or provenance differs")
    expected=native_fingerprint(target,payload,intent)
    need(type(digest) is str and digest==expected,"native stored fingerprint differs")
    return VerifiedAdmission(target,sha(raw),expected)

def verify_admission_and_terminal(db, reviewed, probe, *, after_message_id=None):
    """Correlate admission and exact terminal proof in the same read snapshot.

    Expected admission and probe must be independently pinned. Return only
    the five native fields consumed by evidence_document; no raw identifiers
    or production authority. Receipt and evidence-custody gates remain external.
    """
    admission=verify_admission(db,reviewed)
    evidence=verify_terminal(db,admission.target_session_id,probe,after_message_id=after_message_id)
    return evidence | {"admission_payload_sha256":admission.admission_payload_sha256}

