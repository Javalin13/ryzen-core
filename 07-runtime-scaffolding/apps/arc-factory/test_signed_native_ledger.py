"""Offline native transaction tests; ephemeral DB/key/facts, never VPS data."""
import asyncio
import concurrent.futures
from dataclasses import replace
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest

from autobridge_native_ingress import (
    NativeWakeClaims,SignedQualificationPlan,QualificationAcceptance,
    R2_PLAN,R2_A,R2_B,R2_A_EVIDENCE,deliver_once)
from autobridge_wake import ConsumeWake,DirectiveRevision
from lux_native_decision import ClaimSnapshot,grant_document,sign_reviewed,sha,Refused

PAIRS=(('1'*40,'2'*64),('3'*40,'4'*64))
EVIDENCE=b"synthetic independently reviewed evidence"


class SignedLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys=tempfile.TemporaryDirectory()
        cls.private=Path(cls.keys.name)/'key.pem'
        subprocess.run(['/usr/bin/openssl','genpkey','-algorithm','ED25519','-out',str(cls.private)],
                       check=True,capture_output=True)
        cls.public=subprocess.check_output(['/usr/bin/openssl','pkey','-in',str(cls.private),'-pubout','-outform','DER'])
        cls.key_id=sha(cls.public)

    @classmethod
    def tearDownClass(cls):
        cls.keys.cleanup()

    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'claims.db'
        self.claims=NativeWakeClaims(self.path)
        self.plan=SignedQualificationPlan(PAIRS,key_id=self.key_id)
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO wake_qualification VALUES (1,?,'failed','non_green_or_historical_receipt')",('a'*64,))
            db.execute("INSERT INTO wake_claims VALUES (?,?,?,'receipted',?)",('9'*64,'9'*40,'8'*40,'7'*40))
            db.execute("INSERT INTO wake_missions VALUES (?,?)",('9'*64,'mission-'+'9'*32))
            db.execute("INSERT INTO wake_qualification_slots VALUES (0,?,'AMBER',1,NULL)",('9'*64,))
            db.execute("INSERT INTO wake_qualification_r2 VALUES (1,?,'failed','non_green_or_historical_receipt')",(R2_PLAN,))
            for i,(cycle,base,blob,digest,receipt) in enumerate((R2_A,R2_B)):
                db.execute("INSERT INTO wake_claims VALUES (?,?,?,'receipted',?)",(digest,base,blob,receipt))
                db.execute("INSERT INTO wake_missions VALUES (?,?)",(digest,cycle))
                db.execute("INSERT INTO wake_qualification_slots_r2 VALUES (?,?,'AMBER',1,NULL)",(i,digest))
            db.execute("INSERT INTO wake_r2_resolution VALUES (1,?,?,?,?,'complete',NULL,?,'accepted')",
                       (R2_PLAN,R2_B[2],R2_B[3],R2_A_EVIDENCE,'c'*64))
        self.legacy=self.history()

    def history(self):
        with sqlite3.connect(self.path) as db:
            tables=('wake_qualification','wake_qualification_slots','wake_qualification_r2',
                    'wake_qualification_slots_r2','wake_r2_resolution')
            return tuple(db.execute('SELECT * FROM '+t).fetchall() for t in tables)

    def reserve(self,i=0,plan='signed'):
        blob,digest=PAIRS[i];base=('5' if i==0 else '6')*40
        w=ConsumeWake('Javalin13/ryzen-core','master',base,blob)
        c=DirectiveRevision(base,blob,digest)
        return self.claims.reserve(w,c,'',authenticated=True,actionable=True,is_ancestor=True,
            observed_wake_blob=blob,observed_wake_active_digest=digest,
            qualification=self.plan if plan=='signed' else plan)

    def close(self,i=0,disposition='GREEN',current=True):
        m=self.reserve(i)
        async def yes(_):return True
        self.assertEqual(asyncio.run(deliver_once(self.claims,m,stage_and_authorize=yes,native_admit=yes)),
                         'admitted_not_completed')
        receipt=('b' if i==0 else 'd')*40
        self.assertTrue(self.claims.finish(m,receipt_commit=receipt,verified_receipt=(m.cycle,m.base,m.blob),
                                          reported_disposition=disposition,current_instruction=current))
        return m,receipt

    def decision(self,i,m,receipt,decision='accepted',nonce=None):
        now=int(time.time())
        snap=ClaimSnapshot(self.plan.identity,i,m.cycle,m.base,m.blob,m.digest,receipt,
                           'e'*64,sha(EVIDENCE),'f'*64,13,0,0,'GREEN',True)
        grant=grant_document(snap,nonce or ('a' if i==0 else 'b')*64,now,now+300,self.key_id)
        env=sign_reviewed(grant,reviewed_snapshot=snap,independently_reviewed_evidence=EVIDENCE,
            public=self.public,pinned_key_id=self.key_id,private_path=self.private,now=now,decision=decision)
        return env,(snap,grant,self.public)

    def accept(self,env,ctx):
        return self.claims.accept_signed_qualification(self.plan,env,review_current=lambda *_:ctx)

    def count(self):
        with sqlite3.connect(self.path) as db:
            return db.execute('SELECT COUNT(*) FROM wake_lux_signed_decisions').fetchone()[0]

    def test_schema_addition_preserves_history(self):
        with sqlite3.connect(self.path) as db:
            for t in ('wake_lux_signed_decisions','wake_qualification_slots_lux','wake_qualification_lux'):
                db.execute('DROP TABLE '+t)
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.history(),self.legacy)
        self.assertEqual(self.claims.qualification_status(self.plan),('ready',0))

    def test_two_signed_slots_no_third_and_history_preserved(self):
        self.assertIsNone(self.reserve(1))
        m,r=self.close()
        self.assertIsNone(self.reserve(1))
        env,ctx=self.decision(0,m,r)
        self.assertTrue(self.accept(env,ctx))
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.claims.qualification_status(self.plan),('ready',1))
        with self.assertRaises(PermissionError): self.accept(env,ctx)
        m,r=self.close(1)
        self.assertTrue(self.accept(*self.decision(1,m,r)))
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.claims.qualification_status(self.plan),('complete',None))
        self.assertEqual(self.count(),2)
        self.assertIsNone(self.reserve(0))
        self.assertIsNone(self.reserve(1))
        self.assertEqual(self.history(),self.legacy)
        with self.assertRaises(PermissionError):
            self.claims.qualification_status(replace(self.plan,key_id='0'*64))

    def test_plain_acceptance_refused(self):
        m,r=self.close()
        with self.assertRaises(PermissionError):
            self.claims.accept_qualification(self.plan,QualificationAcceptance(m.cycle,m.base,m.blob,m.digest,r,'accepted'))
        self.assertEqual(self.count(),0)
        self.assertIsNone(self.reserve(1))

    def test_rejection_blocks_second(self):
        m,r=self.close()
        self.assertFalse(self.accept(*self.decision(0,m,r,'rejected')))
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertEqual(self.count(),1)
        self.assertIsNone(self.reserve(1))

    def test_non_green_or_historical_fail_stop(self):
        for state,current in [('AMBER',True),('GREEN',False)]:
            # independent fixture for each failure case
            self.setUp()
            m,r=self.close(disposition=state,current=current)
            with self.assertRaises(PermissionError):self.accept(*self.decision(0,m,r))
            self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
            self.assertEqual(self.count(),0)

    def test_predecessor_drift_and_old_blob_refused(self):
        old=replace(self.plan,cycles=((R2_B[2],R2_B[3]),PAIRS[1]))
        with self.assertRaises(PermissionError):self.claims.qualification_status(old)
        with sqlite3.connect(self.path) as db:db.execute("UPDATE wake_r2_resolution SET state='failed'")
        with self.assertRaises(PermissionError):self.reserve()

    def test_wrong_receipt_or_changed_route_refuses(self):
        m,r=self.close()
        env,ctx=self.decision(0,m,r)
        with self.assertRaises(PermissionError):
            self.accept(env,(replace(ctx[0],receipt='0'*40),ctx[1],ctx[2]))
        replies=iter((ctx,(replace(ctx[0],stop_epoch=1),ctx[1],ctx[2])))
        with self.assertRaises(PermissionError):
            self.claims.accept_signed_qualification(self.plan,env,review_current=lambda *_:next(replies))
        self.assertEqual(self.count(),0)
        self.assertIsNone(self.reserve(1))

    def test_failed_signature_no_write(self):
        m,r=self.close()
        env,ctx=self.decision(0,m,r)
        tampered=env.replace(b'"accepted"',b'"rejected"')
        with self.assertRaises(Refused):self.accept(tampered,ctx)
        self.assertEqual(self.count(),0)

    def test_nonce_reuse_across_slots_rolls_back(self):
        m,r=self.close();self.assertTrue(self.accept(*self.decision(0,m,r)))
        m,r=self.close(1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.accept(*self.decision(1,m,r,nonce='a'*64))
        self.assertEqual(self.count(),1)
        self.assertEqual(self.claims.qualification_status(self.plan),('waiting',None))
        self.assertTrue(self.accept(*self.decision(1,m,r)))

    def test_fault_after_audit_insert_rolls_back(self):
        m,r=self.close()
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TRIGGER simulated_fault BEFORE UPDATE OF decision
                          ON wake_qualification_slots_lux BEGIN SELECT RAISE(ABORT,'fault'); END""")
        env,ctx=self.decision(0,m,r)
        with self.assertRaises(sqlite3.IntegrityError):self.accept(env,ctx)
        self.assertEqual(self.count(),0)
        self.assertEqual(self.claims.qualification_status(self.plan),('waiting',None))
        with sqlite3.connect(self.path) as db:db.execute("DROP TRIGGER simulated_fault")
        self.assertTrue(self.accept(env,ctx))

    def test_concurrent_decisions_one_commit(self):
        m,r=self.close();env,ctx=self.decision(0,m,r)
        def run(_):
            try:return self.accept(env,ctx)
            except PermissionError:return 'refused'
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(run,range(8)))
        self.assertEqual(result.count(True),1)
        self.assertEqual(result.count('refused'),7)
        self.assertEqual(self.count(),1)

    def test_archive_reauthenticates_after_restart(self):
        m,r=self.close();self.assertTrue(self.accept(*self.decision(0,m,r)))
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE wake_lux_signed_decisions SET envelope_bytes=?",(b'{}',))
        with self.assertRaises(Refused):
            NativeWakeClaims(self.path).qualification_status(self.plan)

    def test_rehearsal_read_only_source(self):
        import contextlib,io
        from unittest.mock import patch
        import rehearse_signed_native_ledger as rehearsal
        before=self.path.read_bytes()
        output=io.StringIO()
        with patch.object(rehearsal,"LIVE",self.path),patch.object(rehearsal,"POLICY",self.path.parent/"absent.json"),\
             patch.object(rehearsal.os,"geteuid",return_value=1001),contextlib.redirect_stdout(output):
            rehearsal.main()
        self.assertIn("STATUS=LUX_NATIVE_SIGNED_LEDGER_REHEARSAL_PASS",output.getvalue())
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(self.count(),0)

    def test_rehearsal_refuses_active_policy(self):
        from unittest.mock import patch
        import rehearse_signed_native_ledger as rehearsal
        policy=self.path.parent/"active.json";policy.write_text("{}")
        with patch.object(rehearsal,"LIVE",self.path),patch.object(rehearsal,"POLICY",policy),\
             patch.object(rehearsal.os,"geteuid",return_value=1001),self.assertRaises(RuntimeError):
            rehearsal.main()

    def test_manual_cannot_resume_signed_claim(self):
        m=self.reserve()
        self.assertIsNotNone(m)
        self.assertIsNone(self.reserve(plan=None))
        self.assertTrue(self.claims.halt_qualification(m,'staging_denied'))
        self.assertFalse(self.claims.begin_staging(m))
        self.assertIsNone(self.reserve())

if __name__=='__main__':unittest.main()
