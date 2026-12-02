"""Offline authenticated supervisory envelope protocol.

No network, provider, customer text, or external effects. Each service needs
a separate private database and distinct out-of-band directional HMAC keys.
The envelope contract is not proof of deployed transport or Unix isolation.
"""
import asyncio
import hashlib
import hmac
import json
import re
import sqlite3
import time
import uuid
from contextlib import closing

from .replay_store import ReplayStore

OPS = frozenset({"status", "capacity", "recovery", "health", "canon_reference", "activation_report"})
WORK_OPS = frozenset({"capacity", "recovery", "canon_reference"})
RESULTS = frozenset({"ok", "blocked", "unavailable"})
FIELDS = frozenset({"version", "kind", "arc", "profile", "sender", "recipient",
                    "request_id", "operation", "issued_at", "expires_at",
                    "request_digest", "status", "mac"})
MAX_TTL = 1800
ACTIVATION_STAGES = ("channel_accepted", "two_way_confirmed", "first_task_completed")


def validate_details(operation, details):
    if not isinstance(details, dict):
        raise ValueError("invalid details")
    if operation == "capacity":
        if set(details) != {"disk_free_bytes", "memory_available_kib"} or any(
                type(v) is not int or not 0 <= v < 2**63 for v in details.values()):
            raise ValueError("invalid capacity details")
    elif operation == "recovery":
        if set(details) != {"gateway_active", "prime_bridge_active", "arc_bridge_active"} or any(
                type(v) is not bool for v in details.values()):
            raise ValueError("invalid recovery details")
    elif operation == "canon_reference":
        if (set(details) != {"revision", "sha256", "verified"}
                or type(details["verified"]) is not bool
                or not all(isinstance(details[k], str) and re.fullmatch(pattern, details[k])
                           for k, pattern in (("revision", r"[0-9a-f]{40}"), ("sha256", r"[0-9a-f]{64}")))):
            raise ValueError("invalid canon details")
    else:
        raise ValueError("details not allowed for operation")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest(envelope):
    return hashlib.sha256(canonical({k: v for k, v in envelope.items() if k != "mac"})).hexdigest()


class SupervisoryEndpoint:
    """Durable request/ack/result state for a single scoped service endpoint."""

    def __init__(self, *, state_path, arc, profile, role, signing_key, peer_key, clock=time.time):
        if role not in ("prime", "arc"):
            raise ValueError("invalid role")
        if not all(isinstance(x, str) and re.fullmatch(r"[a-z0-9_-]{1,64}", x) for x in (arc, profile)):
            raise ValueError("invalid scope")
        if not all(isinstance(k, bytes) and len(k) >= 32 for k in (signing_key, peer_key)) or signing_key == peer_key:
            raise ValueError("distinct directional keys required")
        self.arc, self.profile, self.role = arc, profile, role
        self.peer = "arc" if role == "prime" else "prime"
        self._sign, self._verify = signing_key, peer_key
        self.clock = clock
        self.path = ReplayStore(state_path).path
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS supervisor_identity (id INTEGER PRIMARY KEY CHECK(id=1), arc TEXT, profile TEXT, role TEXT)")
            db.execute("INSERT OR IGNORE INTO supervisor_identity VALUES(1,?,?,?)", (arc, profile, role))
            db.execute("""CREATE TABLE IF NOT EXISTS received_activation_events (
                event_id TEXT PRIMARY KEY, stage TEXT NOT NULL UNIQUE)""")
            if db.execute("SELECT arc,profile,role FROM supervisor_identity WHERE id=1").fetchone() != (arc, profile, role):
                raise ValueError("state identity mismatch")
            db.execute("""CREATE TABLE IF NOT EXISTS supervisor_jobs (
                request_id TEXT PRIMARY KEY, direction TEXT NOT NULL,
                request_json TEXT NOT NULL, request_digest TEXT NOT NULL,
                phase TEXT NOT NULL, result_json TEXT
            )""")

    def _seal(self, body):
        return dict(body, mac=hmac.new(self._sign, canonical(body), hashlib.sha256).hexdigest())

    def _validate(self, e):
        if not isinstance(e, dict) or set(e) not in (FIELDS, FIELDS | {"details"}):
            raise ValueError("invalid envelope fields")
        if type(e["version"]) is not int or e["version"] != 1:
            raise ValueError("invalid version")
        for k in FIELDS - {"version", "issued_at", "expires_at"}:
            if not isinstance(e[k], str):
                raise ValueError("invalid envelope type")
        if e["arc"] != self.arc or e["profile"] != self.profile or e["sender"] != self.peer or e["recipient"] != self.role:
            raise ValueError("wrong endpoint scope")
        if not re.fullmatch(r"[0-9a-f]{32}", e["request_id"]) or e["operation"] not in OPS:
            raise ValueError("invalid request identity or operation")
        if type(e["issued_at"]) is not int or type(e["expires_at"]) is not int:
            raise ValueError("invalid timestamps")
        now = int(self.clock())
        if not (e["issued_at"] <= now < e["expires_at"] and 0 < e["expires_at"] - e["issued_at"] <= MAX_TTL):
            raise ValueError("expired or invalid validity window")
        if e["kind"] == "request":
            if e["request_digest"] or e["status"]:
                raise ValueError("invalid request body")
        elif e["kind"] in ("ack", "result"):
            if not re.fullmatch(r"[0-9a-f]{64}", e["request_digest"]):
                raise ValueError("invalid correlation digest")
            if (e["kind"] == "ack" and e["status"] != "accepted") or (e["kind"] == "result" and e["status"] not in RESULTS):
                raise ValueError("invalid reply status")
        else:
            raise ValueError("invalid envelope kind")
        if e["operation"] == "activation_report":
            if e["kind"] == "request":
                if e["sender"] != "arc" or e["recipient"] != "prime" or "details" not in e:
                    raise ValueError("invalid activation report direction")
                validate_activation_details(e["details"])
            elif e["sender"] != "prime" or e["recipient"] != "arc" or "details" in e:
                raise ValueError("invalid activation response")
        elif "details" in e:
            if e["kind"] != "result" or e["status"] not in ("ok", "blocked"):
                raise ValueError("unexpected result details")
            validate_details(e["operation"], e["details"])
        elif e["kind"] == "result" and e["operation"] in WORK_OPS and e["status"] == "ok":
            raise ValueError("work result details required")
        body = {k: v for k, v in e.items() if k != "mac"}
        expected = hmac.new(self._verify, canonical(body), hashlib.sha256).hexdigest()
        if not re.fullmatch(r"[0-9a-f]{64}", e["mac"]) or not hmac.compare_digest(expected, e["mac"]):
            raise ValueError("invalid signature")

    def _insert(self, db, e, direction, phase):
        # No silent eviction of replay history. Stop at a bounded capacity.
        if db.execute("SELECT COUNT(*) FROM supervisor_jobs").fetchone()[0] >= 10000:
            raise RuntimeError("supervisory ledger full; explicit maintenance required")
        try:
            db.execute("INSERT INTO supervisor_jobs VALUES(?,?,?,?,?,NULL)",
                       (e["request_id"], direction, canonical(e).decode(), digest(e), phase))
        except sqlite3.IntegrityError as exc:
            raise ValueError("duplicate request") from exc

    def new_request(self, operation, *, ttl=300, details=None):
        if operation not in OPS or type(ttl) is not int or not 1 <= ttl <= MAX_TTL:
            raise ValueError("invalid operation or TTL")
        if operation == "activation_report":
            if self.role != "arc":
                raise PermissionError("ARC sender required")
            validate_activation_details(details)
        elif details is not None:
            raise ValueError("request details not permitted")
        now = int(self.clock())
        body = dict(version=1, kind="request", arc=self.arc, profile=self.profile,
                    sender=self.role, recipient=self.peer, request_id=uuid.uuid4().hex,
                    operation=operation, issued_at=now, expires_at=now+ttl,
                    request_digest="", status="")
        if details is not None:
            body["details"] = details
        e = self._seal(body)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._insert(db, e, "outgoing", "pending")
        return e

    def accept_request(self, e):
        self._validate(e)
        if e["kind"] != "request":
            raise ValueError("request expected")
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._insert(db, e, "incoming", "received")
            if e["operation"] == "activation_report":
                event,stage = e["details"]["event_id"],e["details"]["stage"]
                previous = db.execute("SELECT event_id,stage FROM received_activation_events WHERE event_id=? OR stage=?", (event,stage)).fetchall()
                if previous and previous != [(event,stage)]:
                    raise ValueError("conflicting activation milestone")
                if not previous:
                    prior = ACTIVATION_STAGES[:ACTIVATION_STAGES.index(stage)]
                    if any(not db.execute("SELECT 1 FROM received_activation_events WHERE stage=?", (p,)).fetchone() for p in prior):
                        raise ValueError("earlier activation report required")
                    db.execute("INSERT INTO received_activation_events VALUES(?,?)",(event,stage))
        return e["request_id"]

    def _reply(self, request, kind, status, details=None):
        now = int(self.clock())
        if not request["issued_at"] <= now < request["expires_at"]:
            raise ValueError("request expired")
        body = dict(version=1, kind=kind, arc=self.arc, profile=self.profile,
                               sender=self.role, recipient=self.peer, request_id=request["request_id"],
                               operation=request["operation"], issued_at=now, expires_at=request["expires_at"],
                               request_digest=digest(request), status=status)
        if details is not None:
            validate_details(request["operation"], details)
            body["details"] = details
        return self._seal(body)

    def acknowledge(self, request_id):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            row = db.execute("SELECT request_json FROM supervisor_jobs WHERE request_id=? AND direction='incoming'", (request_id,)).fetchone()
            if not row:
                raise ValueError("unknown incoming request")
            return self._reply(json.loads(row[0]), "ack", "accepted")

    def complete(self, request_id, status, details=None):
        if status not in RESULTS:
            raise ValueError("invalid result status")
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT request_json,phase,result_json FROM supervisor_jobs WHERE request_id=? AND direction='incoming'", (request_id,)).fetchone()
            if not row:
                raise ValueError("unknown incoming request")
            request = json.loads(row[0])
            if row[1] == "responded":
                saved = json.loads(row[2])
                if saved["status"] != status or saved.get("details") != details or int(self.clock()) >= request["expires_at"]:
                    raise ValueError("result conflict or expiry")
                return saved
            if details is not None and status not in ("ok", "blocked"):
                raise ValueError("unexpected details for result")
            if request["operation"] in WORK_OPS and status == "ok" and details is None:
                raise ValueError("work details required")
            e = self._reply(request, "result", status, details)
            db.execute("UPDATE supervisor_jobs SET phase='responded',result_json=? WHERE request_id=?", (canonical(e).decode(), request_id))
            return e

    def accept_reply(self, e):
        self._validate(e)
        if e["kind"] not in ("ack", "result"):
            raise ValueError("reply expected")
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT request_json,request_digest,phase FROM supervisor_jobs WHERE request_id=? AND direction='outgoing'", (e["request_id"],)).fetchone()
            if not row:
                raise ValueError("unknown request")
            request = json.loads(row[0])
            if (not hmac.compare_digest(row[1], e["request_digest"]) or request["operation"] != e["operation"]
                    or request["expires_at"] != e["expires_at"] or e["issued_at"] < request["issued_at"]):
                raise ValueError("reply correlation mismatch")
            if row[2] == "completed" or (row[2] == "acknowledged" and e["kind"] == "ack"):
                raise ValueError("duplicate or late reply")
            phase = "acknowledged" if e["kind"] == "ack" else "completed"
            db.execute("UPDATE supervisor_jobs SET phase=?,result_json=? WHERE request_id=?",
                       (phase, canonical(e).decode() if phase == "completed" else None, e["request_id"]))
            return phase

    def phase(self, request_id):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            row = db.execute("SELECT phase FROM supervisor_jobs WHERE request_id=?", (request_id,)).fetchone()
            return row[0] if row else None

class ActivationReports:
    """One ARC/profile, one authorized Owner lifecycle. Trusted native hooks only.

    Use a private ReplayStore path, not Git or a temporary substitute in production.
    Record only after actual authenticated Owner-channel evidence, never from model
    text, a typing/receipt acknowledgement or synthetic inference. Run drain in
    the existing background worker, outside the Owner conversation critical path.
    Call recover_interrupted only on exclusive worker startup after old worker stops.
    """
    STAGES = ACTIVATION_STAGES
    DESTINATIONS = ("prime", "founder")

    def __init__(self, state_path):
        self.path = ReplayStore(state_path).path
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS activation_outbox (
                stage TEXT NOT NULL, event_id TEXT NOT NULL, destination TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('pending','sending','sent','uncertain')),
                PRIMARY KEY(stage,destination))""")

    def record(self, stage, *, reporting_disclosed=False):
        """Trusted native hook, never a model tool. The caller must establish
        the applicable reporting policy and disclosure before recording a
        person-linked milestone. System-only health probes use health/status.
        """
        if not isinstance(stage,str) or stage not in self.STAGES:
            raise ValueError("invalid activation stage")
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = self.STAGES[:self.STAGES.index(stage)]
            if any(not db.execute("SELECT 1 FROM activation_outbox WHERE stage=?", (p,)).fetchone() for p in prior):
                raise ValueError("earlier activation evidence required")
            if stage != "channel_accepted" and reporting_disclosed is not True:
                raise PermissionError("person-linked milestone reporting not enabled")
            rows = db.execute("SELECT event_id FROM activation_outbox WHERE stage=?", (stage,)).fetchall()
            if rows:
                if len(rows) != 2 or len(set(rows)) != 1:
                    raise RuntimeError("activation ledger inconsistent")
                return rows[0][0]
            event_id = uuid.uuid4().hex
            db.executemany("INSERT INTO activation_outbox VALUES(?,?,?,'pending')",
                           [(stage,event_id,d) for d in self.DESTINATIONS])
            return event_id

    def restore_confirmed_channel(self, event_id, *, prime_verified, founder_verified):
        """Migration of an existing first-send receipt by a trusted operator.
        Both booleans must come from independently verified actual deliveries,
        never model text. No external send, and no new activation event ID.
        """
        validate_activation_details({"event_id":event_id,"stage":"channel_accepted"})
        if prime_verified is not True or founder_verified is not True:
            raise PermissionError("both existing delivery receipts required")
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT event_id,destination,state FROM activation_outbox WHERE stage='channel_accepted' ORDER BY destination").fetchall()
            expected = [(event_id,d,"sent") for d in sorted(self.DESTINATIONS)]
            if rows:
                if rows != expected:
                    raise ValueError("conflicting existing activation receipt")
                return event_id
            db.executemany("INSERT INTO activation_outbox VALUES(?,?,?,'sent')",
                           [("channel_accepted",event_id,d) for d in self.DESTINATIONS])
        return event_id

    def recover_interrupted(self):
        """PRIME deduplicates event IDs. Telegram has no generic send idempotency."""
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE activation_outbox SET state='pending' WHERE state='sending' AND destination='prime'")
            db.execute("UPDATE activation_outbox SET state='uncertain' WHERE state='sending' AND destination='founder'")

    def status(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            return {(stage,destination):state for stage,destination,state in db.execute(
                "SELECT stage,destination,state FROM activation_outbox")}

    async def drain(self, prime_send, founder_send, timeout=8):
        """Callbacks take a minimal {event_id,stage} dict and return 'accepted'
        only on verified transport acceptance, or 'not_sent' only when known
        not delivered. The PRIME callback must use the authenticated protocol and
        its event dedupe. Founder callback must target the verified Founder lane.
        Unknown Telegram outcome remains uncertain, never blindly retried.
        No callback is allowed to send or replay an Owner message.
        """
        for stage in self.STAGES:
            for dest, callback in (("prime",prime_send),("founder",founder_send)):
                with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute("SELECT event_id,state FROM activation_outbox WHERE stage=? AND destination=?",
                                     (stage,dest)).fetchone()
                    if not row or row[1] != "pending":
                        continue
                    prior = self.STAGES[:self.STAGES.index(stage)]
                    if any(db.execute("SELECT state FROM activation_outbox WHERE stage=? AND destination=?", (p,dest)).fetchone() != ("sent",) for p in prior):
                        continue
                    db.execute("UPDATE activation_outbox SET state='sending' WHERE stage=? AND destination=?",(stage,dest))
                state = "pending" if dest == "prime" else "uncertain"
                try:
                    result = await asyncio.wait_for(callback({"event_id":row[0],"stage":stage}),timeout=timeout)
                    if result == "accepted":
                        state = "sent"
                    elif result == "not_sent" or dest == "prime":
                        state = "pending"
                except Exception:
                    if dest == "prime":
                        state = "pending"
                finally:
                    with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
                        db.execute("UPDATE activation_outbox SET state=? WHERE stage=? AND destination=? AND state='sending'",(state,stage,dest))
        return self.status()


def activation_confirmation(arc, details):
    """Fixed operational wording, not Owner payload. Send only to verified Founder."""
    if not isinstance(arc, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}",arc):
        raise ValueError("invalid ARC")
    validate_activation_details(details)
    if details["stage"] == "channel_accepted":
        return arc.upper()+" — Owner message accepted by the channel. Awaiting genuine Owner follow-up."
    if details["stage"] == "two_way_confirmed":
        return arc.upper()+" — Owner two-way communication confirmed."
    return arc.upper()+" — First authorized Owner task completed and verified."


def validate_activation_details(details):
    if (not isinstance(details,dict) or set(details) != {"event_id","stage"}
            or not isinstance(details["event_id"],str)
            or not re.fullmatch(r"[0-9a-f]{32}",details["event_id"])
            or details["stage"] not in ACTIVATION_STAGES):
        raise ValueError("invalid activation evidence")


def send_activation_report(endpoint, details, exchange):
    """Run in the existing ARC bridge daemon with existing peer-checked exchange.
    exchange(request) returns the authenticated ack/result pair from PRIME.
    A retry uses a fresh envelope for the SAME durable event ID.
    """
    if endpoint.role != "arc":
        raise PermissionError("ARC sender required")
    request = endpoint.new_request("activation_report", details=details)
    response = exchange(request)
    if not isinstance(response,dict) or set(response) != {"ack","result"}:
        raise ValueError("invalid peer reply")
    endpoint.accept_reply(response["ack"])
    if endpoint.accept_reply(response["result"]) != "completed" or response["result"]["status"] != "ok":
        raise RuntimeError("activation report not accepted")
    return "accepted"


def accept_activation_report(endpoint, request):
    """Existing PRIME bridge receiver: store event atomically before ack/result."""
    if endpoint.role != "prime" or request.get("operation") != "activation_report":
        raise PermissionError("PRIME activation receiver required")
    rid = endpoint.accept_request(request)
    return {"ack":endpoint.acknowledge(rid),"result":endpoint.complete(rid,"ok")}
