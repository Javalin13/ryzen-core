"""Offline authenticated supervisory envelope protocol.

No network, provider, customer text, or external effects. Each service needs
a separate private database and distinct out-of-band directional HMAC keys.
The envelope contract is not proof of deployed transport or Unix isolation.
"""
import hashlib
import hmac
import json
import re
import sqlite3
import time
import uuid
from contextlib import closing

from .replay_store import ReplayStore

OPS = frozenset({"status", "capacity", "recovery", "health", "canon_reference"})
WORK_OPS = frozenset({"capacity", "recovery", "canon_reference"})
RESULTS = frozenset({"ok", "blocked", "unavailable"})
FIELDS = frozenset({"version", "kind", "arc", "profile", "sender", "recipient",
                    "request_id", "operation", "issued_at", "expires_at",
                    "request_digest", "status", "mac"})
MAX_TTL = 1800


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
        if "details" in e:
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

    def new_request(self, operation, *, ttl=300):
        if operation not in OPS or type(ttl) is not int or not 1 <= ttl <= MAX_TTL:
            raise ValueError("invalid operation or TTL")
        now = int(self.clock())
        e = self._seal(dict(version=1, kind="request", arc=self.arc, profile=self.profile,
                            sender=self.role, recipient=self.peer, request_id=uuid.uuid4().hex,
                            operation=operation, issued_at=now, expires_at=now+ttl,
                            request_digest="", status=""))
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
