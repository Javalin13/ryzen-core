"""One independently adjudicated remaining slot, immutable historical failures."""
import asyncio
import json
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from autobridge_native_ingress import (
    NativeWakeClaims, QualificationPlan, EvidenceAdjudication, R2_A, R2_PLAN, deliver_once)
from autobridge_auto_host import parse_policy
from autobridge_wake import ConsumeWake, DirectiveRevision

PRE=("37947f8c77f0deafe9a3c490b4f226d369bab801cbb658b8e63d218565599859",
     "33285447b1703c280ef6789e31864baa4d1960ef")
OLD_A=('65663d97692dceb652e1a0e5f5b2626525bbe248','7eb331f1fa6f9cfe19f364753c75663769cb263a11ad28204b72f66902a5c732')
OLD_B=('b01ba4acc1afcce6e25d0ae98b66f501407a9c45','b277e2fcb0c8b94403de5f9891e055cedf169bde442e5f83c879352dc0e2a4a4')
AMEND=('7'*40,'8'*64)

class AdjudicationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'claims.db';self.claims=NativeWakeClaims(self.path)
        self.original=QualificationPlan(((R2_A[2],R2_A[3]),OLD_B),PRE)
        self.plan=replace(self.original,amended_b=AMEND)
        self.assertEqual(self.plan.identity,R2_PLAN)
        self.a=EvidenceAdjudication(*R2_A,'accepted','9'*64)
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO wake_claims VALUES (?,?,?,'receipted',?)",
                       (OLD_A[1],'a'*40,OLD_A[0],PRE[1]))
            db.execute("INSERT INTO wake_missions VALUES (?,?)",(OLD_A[1],'mission-'+'a'*32))
            db.execute("INSERT INTO wake_qualification VALUES (1,?,'failed','non_green_or_historical_receipt')",(PRE[0],))
            db.execute("INSERT INTO wake_qualification_slots VALUES (0,?,'AMBER',1,NULL)",(OLD_A[1],))
            db.execute("INSERT INTO wake_claims VALUES (?,?,?,'receipted',?)",
                       (R2_A[3],R2_A[1],R2_A[2],R2_A[4]))
            db.execute("INSERT INTO wake_missions VALUES (?,?)",(R2_A[3],R2_A[0]))
            db.execute("INSERT INTO wake_qualification_r2 VALUES (1,?,'failed','non_green_or_historical_receipt')",(R2_PLAN,))
            db.execute("INSERT INTO wake_qualification_slots_r2 VALUES (0,?,'AMBER',1,NULL)",(R2_A[3],))
        self.old=self.history()

    def history(self):
        with sqlite3.connect(self.path) as d:
            return tuple(d.execute(q).fetchall() for q in (
              'SELECT * FROM wake_qualification','SELECT * FROM wake_qualification_slots',
              'SELECT * FROM wake_qualification_r2','SELECT * FROM wake_qualification_slots_r2 WHERE ordinal=0'))

    def reserve(self, pair=AMEND, plan='amended'):
        blob,digest=pair;base='e'*40
        w=ConsumeWake('Javalin13/ryzen-core','master',base,blob)
        c=DirectiveRevision(base,blob,digest)
        return self.claims.reserve(w,c,'',authenticated=True,actionable=True,is_ancestor=True,
            observed_wake_blob=blob,observed_wake_active_digest=digest,
            qualification=self.plan if plan=='amended' else plan)

    def dispatch(self,mission,stage=True):
        async def st(_):return stage
        async def ad(_):return True
        return asyncio.run(deliver_once(self.claims,mission,stage_and_authorize=st,native_admit=ad))

    def test_exact_remaining_b_only_amber_review(self):
        with self.assertRaises(PermissionError):self.reserve()
        self.assertTrue(self.claims.adjudicate(self.plan,self.a))
        self.assertEqual(self.claims.qualification_status(self.plan),('ready',1))
        with self.assertRaises(PermissionError):self.claims.qualification_status(self.original)
        self.assertIsNone(self.reserve(OLD_B))
        self.assertIsNone(self.reserve((R2_A[2],R2_A[3])))
        b=self.reserve();self.assertIsNotNone(b)
        self.assertIsNone(self.reserve(plan=None))
        self.claims=NativeWakeClaims(self.path)
        self.assertTrue(self.claims.adjudicate(self.plan,self.a))
        self.assertEqual(self.dispatch(b),'admitted_not_completed')
        self.assertTrue(self.claims.finish(b,receipt_commit='f'*40,verified_receipt=(b.cycle,b.base,b.blob),
            reported_disposition='AMBER',current_instruction=True))
        self.assertEqual(self.claims.qualification_status(self.plan),('waiting',None))
        self.assertIsNone(self.reserve())
        decision=EvidenceAdjudication(b.cycle,b.base,b.blob,b.digest,'f'*40,'accepted','4'*64)
        self.assertTrue(self.claims.adjudicate(self.plan,decision))
        self.assertEqual(self.claims.qualification_status(self.plan),('complete',None))
        self.assertEqual(self.old,self.history())
        self.assertIsNone(self.reserve())
        with self.assertRaises(PermissionError):
            self.claims.adjudicate(self.plan,replace(decision,evidence_sha256='5'*64))

    def test_wrong_evidence_identity_and_amendment_refused(self):
        with self.assertRaises(PermissionError):self.claims.adjudicate(self.plan,replace(self.a,receipt='0'*40))
        self.claims.adjudicate(self.plan,self.a)
        with self.assertRaises(PermissionError):self.claims.adjudicate(self.plan,replace(self.a,evidence_sha256='0'*64))
        with self.assertRaises(PermissionError):self.claims.adjudicate(replace(self.plan,amended_b=('4'*40,'5'*64)),self.a)

    def test_noneligible_b_permanent_stop(self):
        self.claims.adjudicate(self.plan,self.a);b=self.reserve();self.dispatch(b)
        self.claims.finish(b,receipt_commit='f'*40,verified_receipt=(b.cycle,b.base,b.blob),
            reported_disposition='RED',current_instruction=True)
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        with self.assertRaises(PermissionError):
            self.claims.adjudicate(self.plan,EvidenceAdjudication(b.cycle,b.base,b.blob,b.digest,'f'*40,'accepted','4'*64))
        self.assertEqual(self.old,self.history())

    def test_staging_denial_persists_halt(self):
        self.claims.adjudicate(self.plan,self.a)
        b=self.reserve();self.assertEqual(self.dispatch(b,False),'not_authorized_or_stale')
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertIsNone(self.reserve())
        self.assertEqual(self.old,self.history())

    def test_policy_requires_separate_evidence_and_no_legacy_decisions(self):
        data=dict(enabled=True,scope='reviewed-read-only-canary',blob=R2_A[2],
                    route='r',session='s',runtime_epoch='1',stop_epoch=0,native_epoch=0,
                    qualification=[dict(blob=b,active_digest=d) for b,d in self.original.cycles],
                    recovery_from=dict(plan_id=PRE[0],receipt=PRE[1]),acceptances=[],
                    amended_b=dict(blob=AMEND[0],active_digest=AMEND[1]),
                    adjudications=[self.a.__dict__])
        p=parse_policy(json.dumps(data).encode())
        self.assertEqual(p.qualification.identity,R2_PLAN)
        self.assertEqual(p.qualification.at(1),AMEND)
        self.assertEqual(p.adjudications,(self.a,))
        with self.assertRaises(ValueError):parse_policy(json.dumps(dict(data,adjudications=[])).encode())
