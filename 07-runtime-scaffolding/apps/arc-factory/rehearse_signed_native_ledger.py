"""Rehearse the signed native ledger on a private SQLite backup, never live.

Run as PRIME, with reviewed candidate modules in a scratch directory. All
claims, keys, decisions and edits in the rehearsal are synthetic or on its
temporary copy; the script never loads the production LUX secret or policy.
"""
from pathlib import Path
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing

# A pinned launcher puts its reviewed scratch directory and trusted installed
# dependencies on sys.path; no dynamic import from the live claims database.
from autobridge_native_ingress import NativeWakeClaims,SignedQualificationPlan
from autobridge_wake import ConsumeWake,DirectiveRevision
from lux_native_decision import ClaimSnapshot,grant_document,sign_reviewed,sha

LIVE=Path("/home/prime/.hermes/ryz3n-autobridge/master-claims.sqlite3")
POLICY=Path("/opt/ryz3n-prime-control/autowake-canary.json")
OLD=('wake_qualification','wake_qualification_slots','wake_qualification_r2',
     'wake_qualification_slots_r2','wake_r2_resolution')
ENV={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C"}


def need(condition,reason):
    if not condition:raise RuntimeError(reason)


def history(db):
    return tuple(db.execute("SELECT * FROM "+t+" ORDER BY 1").fetchall() for t in OLD)


def read_live():
    db=sqlite3.connect(LIVE.as_uri()+"?mode=ro",uri=True,timeout=10)
    db.execute("PRAGMA query_only=ON")
    return db


def check_disabled():
    need(not os.path.lexists(POLICY),"production policy present; rehearsal refused")


def main():
    need(os.geteuid()==1001,"run as PRIME, not root")
    os.umask(0o077)
    check_disabled()
    need(LIVE.is_file() and not LIVE.is_symlink(),"live claims path invalid")
    with tempfile.TemporaryDirectory(prefix="ryz3n-lux-ledger-rehearsal-") as directory:
        p=Path(directory); copy=p/"claims-copy.sqlite3"
        with closing(read_live()) as source,closing(sqlite3.connect(copy)) as target:
            source.backup(target)
            need(target.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"copy integrity failed")
            before=history(target)
            need(target.execute("SELECT COUNT(*) FROM wake_claims WHERE state!='receipted'").fetchone()==(0,),
                 "outstanding live claims in snapshot")
            prior_count=target.execute("SELECT COUNT(*) FROM wake_claims").fetchone()[0]
            print("READ_ONLY_LIVE_BACKUP=PASS",flush=True)
        claims=NativeWakeClaims(copy)
        private=p/"ephemeral.pem"
        subprocess.run(["/usr/bin/openssl","genpkey","-algorithm","ED25519","-out",str(private)],
                       env=ENV,capture_output=True,check=True,timeout=15)
        public=subprocess.check_output(["/usr/bin/openssl","pkey","-in",str(private),"-pubout","-outform","DER"],
                                       env=ENV,timeout=15)
        pairs=tuple((secrets.token_hex(20),secrets.token_hex(32)) for _ in range(2))
        plan=SignedQualificationPlan(pairs,key_id=sha(public))
        need(claims.qualification_status(plan)==("ready",0),"candidate namespace not fresh")
        print("EXACT_HISTORICAL_R2_GATE=PASS",flush=True)
        for i,(blob,digest) in enumerate(pairs):
            base=secrets.token_hex(20)
            revision=DirectiveRevision(base,blob,digest)
            wake=ConsumeWake("Javalin13/ryzen-core","master",base,blob)
            m=claims.reserve(wake,revision,"",authenticated=True,actionable=True,is_ancestor=True,
                             observed_wake_blob=blob,observed_wake_active_digest=digest,qualification=plan)
            need(m is not None,"synthetic reserve failed")
            need(claims.begin_staging(m) and claims.begin_pinned(m) and claims.mark_dispatched(m.digest),
                 "synthetic native claim transition failed")
            receipt=secrets.token_hex(20)
            need(claims.finish(m,receipt_commit=receipt,verified_receipt=(m.cycle,m.base,m.blob),
                               reported_disposition="GREEN",current_instruction=True),"synthetic receipt failed")
            evidence=b"REHEARSAL ONLY: synthetic evidence "+str(i).encode()
            snapshot=ClaimSnapshot(plan.identity,i,m.cycle,m.base,m.blob,m.digest,receipt,
                                   sha(b"synthetic report"),sha(evidence),sha(b"synthetic route"),
                                   1,0,0,"GREEN",True)
            now=int(time.time())
            grant=grant_document(snapshot,secrets.token_hex(32),now,now+300,plan.key_id)
            envelope=sign_reviewed(grant,reviewed_snapshot=snapshot,independently_reviewed_evidence=evidence,
                                   public=public,pinned_key_id=plan.key_id,private_path=private,now=now,decision="accepted")
            need(claims.accept_signed_qualification(plan,envelope,review_current=lambda *_:(snapshot,grant,public)),
                 "synthetic signed decision failed")
            claims=NativeWakeClaims(copy)
            need(claims.qualification_status(plan)==(("ready",1) if i==0 else ("complete",None)),
                 "reopened candidate position differs")
            print("SYNTHETIC_SIGNED_CYCLE_"+str(i+1)+"=PASS",flush=True)
        with closing(sqlite3.connect(copy)) as db:
            need(history(db)==before,"historical records changed in copy")
            need(db.execute("SELECT COUNT(*) FROM wake_claims").fetchone()==(prior_count+2,),"budget differs")
            need(db.execute("SELECT COUNT(*) FROM wake_lux_signed_decisions").fetchone()==(2,),"audit count differs")
            need(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"rehearsed database integrity failed")
        with closing(read_live()) as db:
            db.execute("BEGIN")
            need(history(db)==before,"live predecessor history changed during rehearsal")
            need(db.execute("SELECT COUNT(*) FROM wake_claims").fetchone()==(prior_count,),"live claims changed during rehearsal")
            need(db.execute("SELECT COUNT(*) FROM wake_claims WHERE state!='receipted'").fetchone()==(0,),
                 "live outstanding claim appeared during rehearsal")
        check_disabled()
        print("HISTORICAL_LEDGER_PRESERVED=PASS")
        print("REHEARSAL_SIGNED_BUDGET=2")
        print("PRODUCTION_POLICY_CREATED=NO")
        print("PRODUCTION_CLAIMS_WRITTEN_BY_REHEARSAL=NO")
        print("AUTOMATIC_WAKE_AUTHORIZED=NO")
        print("STATUS=LUX_NATIVE_SIGNED_LEDGER_REHEARSAL_PASS")


if __name__=="__main__":
    try: main()
    except Exception as exc:
        # Never dump raw claim/evidence or connection context.
        print("BLOCKED: "+type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
