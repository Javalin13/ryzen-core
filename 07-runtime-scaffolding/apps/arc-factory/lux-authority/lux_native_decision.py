"""Offline-reviewed native LUX decision authentication seam.

This module does not poll, arm policy, alter claims, admit work, or sign on
request from PRIME. The host MUST obtain grant and current independently
verified evidence from its trusted boundary, not from the transport envelope.
No live integration is authorized by importing this module.
"""
import base64
import hashlib
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

PROTOCOL = "RYZ3N-LUX-NATIVE-DECISION/1"
DOMAIN = PROTOCOL.encode("ascii") + b"\0"
MAX_DOCUMENT = 16384
MAX_TTL = 7200
SPKI = bytes.fromhex("302a300506032b6570032100")
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}


class Refused(ValueError):
    """Invalid or unauthorized decision material."""


def need(ok, reason):
    if not ok:
        raise Refused(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _unique(pairs):
    out = {}
    for key, value in pairs:
        need(key not in out, "duplicate JSON key")
        out[key] = value
    return out


def parse(raw):
    need(type(raw) is bytes and 0 < len(raw) <= MAX_DOCUMENT, "invalid document size")
    try:
        obj = json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        need(type(obj) is dict and canonical(obj) == raw, "noncanonical document")
    except (UnicodeError, ValueError, RecursionError, TypeError) as exc:
        raise Refused("invalid canonical document") from exc
    return obj


def _hex(value, n):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{%d}" % n, value) is not None


def _integer(value):
    return type(value) is int and 0 <= value <= 2**53-1


@dataclass(frozen=True)
class ClaimSnapshot:
    """Host-reviewed native claim plus independent evidence identities.

    route_sha256 is a digest of the *host's* canonical authenticated route
    binding, including session and authority identity. No route secrets here.
    """
    plan_id: str
    ordinal: int
    cycle: str
    base: str
    blob: str
    digest: str
    receipt: str
    report_sha256: str
    evidence_sha256: str
    route_sha256: str
    runtime_epoch: int
    stop_epoch: int
    native_epoch: int
    reported_disposition: str
    current_instruction: bool

    def __post_init__(self):
        need(all(_hex(getattr(self, k), 64) for k in (
            "plan_id", "digest", "report_sha256", "evidence_sha256", "route_sha256"
        )), "invalid digest")
        need(all(_hex(getattr(self, k), 40) for k in ("base", "blob", "receipt")),
             "invalid Git identity")
        need(type(self.cycle) is str and re.fullmatch("mission-[a-f0-9]{32}", self.cycle),
             "invalid mission identity")
        need(type(self.ordinal) is int and self.ordinal in (0, 1), "invalid bounded slot")
        need(all(_integer(getattr(self, k)) for k in ("runtime_epoch","stop_epoch","native_epoch")),
             "invalid authority fence")
        need(self.reported_disposition in ("GREEN", "AMBER", "RED")
             and type(self.current_instruction) is bool, "invalid receipt classification")
        need(self.current_instruction is True, "historical receipt")

    def payload(self):
        return dict(vars(self))


@dataclass(frozen=True)
class VerifiedDecision:
    snapshot: ClaimSnapshot
    decision: str
    nonce: str
    envelope_sha256: str
    grant_sha256: str
    expires_at: int

    def native_acceptance(self, plan):
        """Map only to the existing normal GREEN native qualification.

        The live host must transactionally validate fresh snapshot, nonce,
        exact signed envelope, plan and fences when consuming this object.
        Legacy R2 AMBER exception is deliberately not supported here.
        """
        from autobridge_native_ingress import QualificationPlan, QualificationAcceptance
        need(isinstance(plan, QualificationPlan) and plan.amended_b is None
             and plan.identity == self.snapshot.plan_id
             and plan.at(self.snapshot.ordinal) == (self.snapshot.blob,self.snapshot.digest),
             "native plan differs or historical exception")
        s = self.snapshot
        return QualificationAcceptance(s.cycle,s.base,s.blob,s.digest,s.receipt,self.decision)


def _pub(public):
    need(type(public) is bytes and len(public) == len(SPKI)+32 and public.startswith(SPKI),
         "expected Ed25519 SPKI DER")
    return sha(public)


def grant_document(snapshot, nonce, now, expires, key_id):
    """Construct an exact grant for a trusted Founder/host caller, not an issuer."""
    need(isinstance(snapshot, ClaimSnapshot), "trusted snapshot required")
    need(_hex(nonce,64) and _hex(key_id,64), "invalid grant identity")
    need(_integer(now) and _integer(expires) and 0 < expires-now <= MAX_TTL,
         "invalid grant lifetime")
    return canonical({"protocol":PROTOCOL,"key_id":key_id,"nonce":nonce,
                      "issued_at":now,"expires_at":expires,"claim":snapshot.payload()})


def _grant(raw, snapshot, public, pinned_key_id, now):
    need(_integer(now) and _hex(pinned_key_id,64) and _pub(public)==pinned_key_id,
         "trusted LUX key differs")
    g = parse(raw)
    need(set(g)=={"protocol","key_id","nonce","issued_at","expires_at","claim"},
         "invalid grant fields")
    need(g["protocol"]==PROTOCOL and g["key_id"]==pinned_key_id and _hex(g["nonce"],64),
         "grant authority differs")
    need(_integer(g["issued_at"]) and _integer(g["expires_at"])
         and 0 < g["expires_at"]-g["issued_at"] <= MAX_TTL
         and g["issued_at"] <= now < g["expires_at"], "grant expired or not yet valid")
    need(isinstance(snapshot, ClaimSnapshot) and canonical(g["claim"])==canonical(snapshot.payload()),
         "current reviewed native claim differs")
    return g


def _decision(g, raw_grant, decision):
    need(decision in ("accepted","rejected"), "invalid independent disposition")
    if decision == "accepted":
        need(g["claim"]["reported_disposition"]=="GREEN", "normal native acceptance requires GREEN")
    return {"protocol":PROTOCOL,"grant_sha256":sha(raw_grant),"decision":decision}


def _crypto(message, public, signature=None, private_path=None):
    """OpenSSL Ed25519 raw message signing/verification, never shell commands."""
    with tempfile.TemporaryDirectory(prefix="lux-native-crypto-") as directory:
        p = Path(directory)
        (p/"message").write_bytes(DOMAIN + canonical(message))
        if signature is None:
            args = ["-sign","-inkey",str(private_path)]
        else:
            (p/"public.der").write_bytes(public)
            (p/"signature").write_bytes(signature)
            args = ["-verify","-pubin","-keyform","DER","-inkey",str(p/"public.der"),
                    "-sigfile",str(p/"signature")]
        try:
            r = subprocess.run(["/usr/bin/openssl","pkeyutl",*args,"-rawin","-in",str(p/"message")],
                               stdin=subprocess.DEVNULL, capture_output=True, env=ENV, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Refused("cryptographic operation unavailable") from exc
        need(r.returncode==0, "cryptographic operation refused")
        if signature is None:
            need(len(r.stdout)==64, "invalid Ed25519 signature")
            return r.stdout


def sign_reviewed(raw_grant, *, reviewed_snapshot, independently_reviewed_evidence,
                  public, pinned_key_id, private_path, now, decision):
    """LUX-side primitive ONLY; caller must independently verify evidence and grant.

    No CLI, watcher hook, remote request handler or service is provided. The
    deployed LUX signer must restrict access to this primitive and its key.
    """
    g = _grant(raw_grant, reviewed_snapshot, public, pinned_key_id, now)
    need(type(independently_reviewed_evidence) is bytes
         and sha(independently_reviewed_evidence)==reviewed_snapshot.evidence_sha256,
         "independently reviewed evidence differs")
    body = _decision(g,raw_grant,decision)
    signature = _crypto(body,public,private_path=private_path)
    _crypto(body,public,signature=signature)  # signing key must match pinned public key
    return canonical({"body":body,"signature":base64.b64encode(signature).decode("ascii")})


def verify(raw_envelope, *, trusted_grant, current_snapshot, public, pinned_key_id, now):
    """Authenticate candidate against local trusted grant and fresh snapshot.

    Read-only. Does NOT spend the nonce or update the qualification ledger.
    """
    g = _grant(trusted_grant,current_snapshot,public,pinned_key_id,now)
    e = parse(raw_envelope)
    need(set(e)=={"body","signature"} and type(e["body"]) is dict
         and type(e["signature"]) is str, "invalid signed envelope")
    body = e["body"]
    need(set(body)=={"protocol","grant_sha256","decision"}
         and body==_decision(g,trusted_grant,body["decision"]), "envelope differs from trusted grant")
    try:
        signature = base64.b64decode(e["signature"],validate=True)
    except (ValueError,TypeError) as exc:
        raise Refused("invalid signature encoding") from exc
    need(len(signature)==64 and base64.b64encode(signature).decode("ascii")==e["signature"],
         "invalid Ed25519 signature encoding")
    _crypto(body,public,signature=signature)
    return VerifiedDecision(current_snapshot,body["decision"],g["nonce"],
                            sha(raw_envelope),sha(trusted_grant),g["expires_at"])
