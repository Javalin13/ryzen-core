"""One-way, signed LUX ACK transport pilot. Deliberately cannot authorize a wake.

Core protocol: a host-created challenge is single-use, time-bounded, and bound
to an exact historical evidence tuple. The Git carrier is untrusted. Only the
pinned pilot Ed25519 key can attest to the challenge. All writes are in a
separate test ledger; no production claim, policy or service is modified.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

PROTOCOL = "RYZ3N-LUX-ACK-PILOT/1"
SCOPE = "transport-test-only"
ISSUER = "LUX-EPHEMERAL-PILOT-20261220"
AUDIENCE = "PRIME-VPS-M01-ACK-PILOT"
DOMAIN = b"RYZ3N-LUX-ACK-PILOT/1\x00"
TTL = 1800
MAX_BYTES = 8192
OPENSSL = "/usr/bin/openssl"
# RFC 8410: Ed25519 SPKI, absent parameters, 32-byte public key.
SPKI_PREFIX = bytes.fromhex("302a300506032b6570032100")
PUBLIC_DER = base64.b64decode("MCowBQYDK2VwAyEA7l9OdDrCrrWRoZfv3uT4ifgjJn/V8Mq7sDM4DoMF6Uw=")
KEY_ID = "e875b0683a4d9c02070dfc03b62fde2a58838fce70b7b5bacf3354b79e5ff2dc"
BINDING = {
    "plan_id": "9481290042f86a354d0096a4d0d8b0bfb89ee0c1478714038e400a73870da7de",
    "cycle": "mission-942479fad45b4ff2a6bc195bf8d1a5ec",
    "base": "846ccd09cafe3f9ccca49b6643c4100ca40c2960",
    "blob": "eba7ee8b0ae0bc0ffe1624d7d7d587c38035f71d",
    "active_digest": "671952d1fb9433d6b2d528ce5914fc818ca4cba4ef82be0e0d5e5658d326909b",
    "receipt": "d92dbb45f734168e867728135f2f95932423adbe",
    "report_sha256": "a10ba2177cea992e0d3da3bdceaf31fe71ecc3b0cdf89f6493493de3e796fb3c",
    "evidence_sha256": "12f5d9a4fbc920ca9077d14c374c71b272c799d4e285c6d602ab2928d5d7144b",
}
ROOT = Path("/var/lib/ryz3n-lux-ack-pilot-20261220")
EVIDENCE = Path("/var/lib/ryz3n-r05-maintenance/m01-r2-adjudication-prepared/m01-r2-b-evidence.json")
AUTO_POLICY = Path("/opt/ryz3n-prime-control/autowake-canary.json")


class Refusal(ValueError):
    """Malformed, unauthenticated, stale, out-of-scope or spent ACK."""


def need(test, message):
    if not test:
        raise Refusal(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def duplicate_free(pairs):
    out = {}
    for key, value in pairs:
        need(key not in out, "duplicate JSON key")
        out[key] = value
    return out


def parse(raw):
    need(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "invalid document size")
    try:
        obj = json.loads(raw.decode("ascii"), object_pairs_hook=duplicate_free,
                         parse_constant=lambda _: (_ for _ in ()).throw(Refusal("nonfinite JSON value")))
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise Refusal("invalid JSON") from exc
    need(type(obj) is dict and raw == canonical(obj), "noncanonical document")
    return obj


def key_id(public_der):
    need(type(public_der) is bytes and len(public_der) == 44
         and public_der.startswith(SPKI_PREFIX), "expected Ed25519 public key")
    return sha(public_der)


def valid_epoch(value):
    return type(value) is int and 0 <= value <= 4102444800


def challenge(now, public_der=PUBLIC_DER):
    need(valid_epoch(now), "invalid host clock")
    return dict(protocol=PROTOCOL, scope=SCOPE, issuer=ISSUER, audience=AUDIENCE,
                key_id=key_id(public_der), nonce=secrets.token_hex(32),
                issued_at=now, expires_at=now+TTL, binding=dict(BINDING))


def validate_challenge(value, public_der):
    need(type(value) is dict and set(value) == {
        "protocol", "scope", "issuer", "audience", "key_id", "nonce",
        "issued_at", "expires_at", "binding"
    }, "challenge fields differ")
    need(value["protocol"] == PROTOCOL and value["scope"] == SCOPE
         and value["issuer"] == ISSUER and value["audience"] == AUDIENCE
         and value["key_id"] == key_id(public_der) and value["binding"] == BINDING,
         "challenge authority or historical binding differs")
    need(type(value["nonce"]) is str and re.fullmatch("[0-9a-f]{64}",value["nonce"]),
         "invalid nonce")
    need(valid_epoch(value["issued_at"]) and valid_epoch(value["expires_at"])
         and value["expires_at"]-value["issued_at"] == TTL, "invalid lifetime")


def openssl(*args):
    try:
        return subprocess.run([OPENSSL, *map(str,args)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=False,
            env={"PATH":"/usr/bin:/bin","LANG":"C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Refusal("OpenSSL unavailable") from exc


def sign_for_pilot(value, private_key, public_der, now):
    """Independent pilot sender only. Never invoke on PRIME with a LUX key."""
    validate_challenge(value, public_der)
    need(valid_epoch(now) and value["issued_at"] <= now < value["expires_at"],
         "challenge is not current")
    body = {"challenge":value, "decision":"ACK_TEST_ONLY", "signed_at":now}
    with tempfile.TemporaryDirectory(prefix="lux-ack-sign-") as directory:
        p = Path(directory)
        (p/"message").write_bytes(DOMAIN+canonical(body))
        proc = openssl("pkeyutl","-sign","-inkey",private_key,"-rawin",
                       "-in",p/"message","-out",p/"signature")
        need(proc.returncode == 0,"pilot signature failed")
        sig = (p/"signature").read_bytes()
    need(len(sig) == 64,"unexpected signature length")
    return canonical({"body":body,"signature":base64.b64encode(sig).decode("ascii")})


def verify(envelope, expected, public_der, now):
    """Validate and return exact challenge hash; performs no writes."""
    validate_challenge(expected, public_der)
    need(valid_epoch(now), "invalid verifier clock")
    body = parse(envelope)
    need(set(body)=={"body","signature"} and type(body["body"]) is dict,
         "invalid envelope fields")
    signed = body["body"]
    need(set(signed)=={"challenge","decision","signed_at"}, "invalid signed fields")
    validate_challenge(signed["challenge"],public_der)
    need(signed["challenge"] == expected, "not the outstanding challenge")
    need(signed["decision"] == "ACK_TEST_ONLY", "production decision prohibited")
    stamp = signed["signed_at"]
    need(valid_epoch(stamp) and expected["issued_at"] <= stamp <= now
         and now < expected["expires_at"], "expired or future acknowledgement")
    need(type(body["signature"]) is str, "invalid signature encoding")
    try:
        sig = base64.b64decode(body["signature"],validate=True)
    except (ValueError,TypeError) as exc:
        raise Refusal("invalid signature encoding") from exc
    need(len(sig)==64 and base64.b64encode(sig).decode("ascii")==body["signature"],
         "invalid Ed25519 signature")
    with tempfile.TemporaryDirectory(prefix="lux-ack-verify-") as directory:
        p=Path(directory)
        (p/"pub.der").write_bytes(public_der)
        (p/"message").write_bytes(DOMAIN+canonical(signed))
        (p/"signature").write_bytes(sig)
        result=openssl("pkeyutl","-verify","-pubin","-keyform","DER",
             "-inkey",p/"pub.der","-rawin","-in",p/"message","-sigfile",p/"signature")
        need(result.returncode == 0, "signature verification failed")
    return sha(canonical(expected))


class PilotLedger:
    """Atomic one-slot ledger; no linkage to wake claims or production policy."""
    def __init__(self,path,public_der=PUBLIC_DER):
        self.path=Path(path)
        self.public_der=public_der
        key_id(public_der)

    def connect(self,create=False):
        if not create:
            need(self.path.is_file(),"pilot ledger not initialized")
        mode="rwc" if create else "rw"
        db=sqlite3.connect(self.path.absolute().as_uri()+"?mode="+mode, uri=True,
                          timeout=15,isolation_level=None)
        db.execute("PRAGMA synchronous=FULL")
        return db

    def init(self,now):
        db=self.connect(create=True)
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS pilot (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                challenge BLOB NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('pending','acknowledged')),
                envelope BLOB, envelope_sha TEXT, acknowledged_at INTEGER,
                CHECK((state='pending' AND envelope IS NULL AND envelope_sha IS NULL AND acknowledged_at IS NULL)
                 OR (state='acknowledged' AND envelope IS NOT NULL AND envelope_sha IS NOT NULL AND acknowledged_at IS NOT NULL))
            )""")
            row=db.execute("SELECT challenge,state FROM pilot WHERE singleton=1").fetchone()
            if row:
                value=parse(row[0]);validate_challenge(value,self.public_der)
                need(row[1]=="pending","pilot already spent; no rearming")
            else:
                value=challenge(now,self.public_der)
                db.execute("INSERT INTO pilot VALUES(1,?,'pending',NULL,NULL,NULL)",(canonical(value),))
            db.commit()
            return value
        finally:
            db.close()

    def consume(self,envelope,now=None):
        db=self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT challenge,state FROM pilot WHERE singleton=1").fetchone()
            need(row is not None and row[1]=="pending","pilot already spent or absent")
            actual_now=int(time.time()) if now is None else now
            verify(envelope,parse(row[0]),self.public_der,actual_now)
            # Recheck real time after verification, before committing.
            committed_at=int(time.time()) if now is None else now
            need(committed_at < parse(row[0])["expires_at"],"ack expired during verification")
            h=sha(envelope)
            changed=db.execute("""UPDATE pilot SET state='acknowledged',envelope=?,
                envelope_sha=?,acknowledged_at=? WHERE singleton=1 AND state='pending'""",
                (envelope,h,committed_at)).rowcount
            need(changed==1,"pilot replay or unexpected state")
            db.commit()
            return h
        finally:
            db.close()

    def status(self):
        need(self.path.is_file(),"pilot ledger not initialized")
        db=sqlite3.connect(self.path.absolute().as_uri()+"?mode=ro",uri=True,timeout=10)
        try:
            row=db.execute("SELECT challenge,state,envelope_sha,acknowledged_at FROM pilot WHERE singleton=1").fetchone()
            need(row is not None,"pilot missing")
            return dict(state=row[1],challenge_sha256=sha(row[0]),
                        envelope_sha256=row[2],acknowledged_at=row[3])
        finally:
            db.close()


def trusted(path,kind="file"):
    for p in (path,*path.parents):
        st=p.lstat()
        expected=stat.S_ISDIR if p!=path or kind=="dir" else stat.S_ISREG
        need(expected(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,
             "untrusted root path: "+p.name)


def historical_evidence():
    # The finalized host evidence is immutable input to this test, not a new
    # adjudication. This also refuses to run while the old AutoWake policy is armed.
    need(not os.path.lexists(AUTO_POLICY),"old AutoWake policy present; pilot refused")
    trusted(EVIDENCE)
    raw=EVIDENCE.read_bytes()
    need(sha(raw)==BINDING["evidence_sha256"],"historical evidence archive differs")
    obj=json.loads(raw)
    for k in ("cycle","base","blob","receipt","report_sha256"):
        need(obj.get(k)==BINDING[k],"historical evidence binding differs: "+k)
    need(obj.get("digest")==BINDING["active_digest"]
         and obj.get("tool_message_id")==12132,"historical native evidence differs")
    need(key_id(PUBLIC_DER)==KEY_ID,"pinned pilot key mismatch")


def main(argv):
    need(os.geteuid()==0,"root operator required for isolated host pilot")
    os.umask(0o077)
    need(argv in (["--init"],["--status"]) or len(argv)==2 and argv[0]=="--consume",
         "use --init, --status or --consume <root-owned envelope>")
    historical_evidence()
    if argv==["--init"]:
        trusted(ROOT.parent,"dir")
        ROOT.mkdir(mode=0o700,exist_ok=True)
    trusted(ROOT,"dir")
    need(stat.S_IMODE(ROOT.stat().st_mode)==0o700,"pilot directory must be 0700")
    database=ROOT/"pilot.sqlite3"
    if os.path.lexists(database):
        trusted(database)
        need(stat.S_IMODE(database.stat().st_mode)==0o600,"pilot ledger must be 0600")
    ledger=PilotLedger(database)
    if argv==["--init"]:
        value=ledger.init(int(time.time()))
        print("PILOT_PUBLIC_KEY_SHA256="+KEY_ID)
        # All other challenge fields are pinned by the reviewed source.
        print("CHALLENGE_NONCE="+value["nonce"])
        print("CHALLENGE_ISSUED_AT="+str(value["issued_at"]))
        print("CHALLENGE_EXPIRES_AT="+str(value["expires_at"]))
        print("CHALLENGE_SHA256="+sha(canonical(value)))
        print("STATUS=LUX_ACK_PILOT_CHALLENGE_READY")
    elif argv==["--status"]:
        print(canonical(ledger.status()).decode())
    else:
        source=Path(argv[1]).absolute()
        trusted(source)
        with source.open("rb") as f:
            raw=f.read(MAX_BYTES+1)
        h=ledger.consume(raw)
        print("VERIFIED_PILOT_ACK_SHA256="+h)
        print("PILOT_LEDGER_STATE=acknowledged")
        print("STATUS=LUX_ACK_TRANSPORT_PILOT_ACCEPTED")
    print("PRODUCTION_POLICY_MODIFIED=NO")
    print("PRODUCTION_CLAIMS_MODIFIED=NO")
    print("AUTOMATIC_WAKE_AUTHORIZED=NO")


if __name__=="__main__":
    try: main(sys.argv[1:])
    except (Refusal,OSError,sqlite3.Error) as exc:
        print("PILOT_REFUSED: "+str(exc),file=sys.stderr)
        raise SystemExit(1)
