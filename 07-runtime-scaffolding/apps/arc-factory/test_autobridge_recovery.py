"""One explicit successor to the exact failed, closed AMBER program."""
from dataclasses import replace
import json
import sqlite3
import unittest

import test_autobridge_qualification as original_tests
from autobridge_native_ingress import NativeWakeClaims, QualificationPlan
from autobridge_auto_host import parse_policy


class RecoveryTests(unittest.TestCase):
    reserve = original_tests.QualificationTests.reserve
    deliver = original_tests.QualificationTests.deliver
    close = original_tests.QualificationTests.close
    def setUp(self):
        original_tests.QualificationTests.setUp(self)
        self.original = self.plan

    def snapshot_original(self):
        with sqlite3.connect(self.path) as db:
            return tuple(db.execute('SELECT * FROM '+t).fetchall() for t in
                         ('wake_qualification','wake_qualification_slots'))

    def fail_primary(self, disposition='AMBER', current=True):
        first=self.reserve()
        self.deliver(first)
        self.close(first,disposition=disposition,current=current)
        self.primary=self.snapshot_original()
        self.plan=QualificationPlan((('3'*40,'4'*64),('5'*40,'6'*64)),
                                    (self.original.identity,'1'*40))
        return first

    def test_exact_recovery_two_cycles_preserve_original(self):
        prior=self.fail_primary()
        r1=self.reserve()
        self.assertNotEqual(prior.cycle,r1.cycle)
        self.assertIsNone(self.reserve(qualification=None))
        self.assertEqual(self.deliver(r1),'admitted_not_completed')
        # Receipt anchors must be unique.
        self.assertTrue(self.claims.finish(r1,receipt_commit='3'*40,
            verified_receipt=(r1.cycle,r1.base,r1.blob),
            reported_disposition='GREEN',current_instruction=True))
        from autobridge_native_ingress import QualificationAcceptance
        ack=QualificationAcceptance(r1.cycle,r1.base,r1.blob,r1.digest,'3'*40,'accepted')
        self.assertIsNone(self.reserve(1))
        self.assertTrue(self.claims.accept_qualification(self.plan,ack))
        self.claims=NativeWakeClaims(self.path)
        r2=self.reserve(1)
        self.assertEqual(self.deliver(r2),'admitted_not_completed')
        ack2=self.close(r2,1)
        self.assertTrue(self.claims.accept_qualification(self.plan,ack2))
        self.assertEqual(self.claims.qualification_status(self.plan),('complete',None))
        self.assertEqual(self.claims.qualification_status(self.original),('failed',None))
        self.assertEqual(self.primary,self.snapshot_original())
        self.assertEqual(self.claims.status(prior.digest),('receipted','1'*40))
        self.assertIsNone(self.reserve())
        other=QualificationPlan((('7'*40,'8'*64),('9'*40,'a'*64)),self.plan.predecessor)
        with self.assertRaises(PermissionError):self.claims.qualification_status(other)

    def test_wrong_predecessor_and_replay_refusal(self):
        self.fail_primary()
        for prior in (('0'*64,'1'*40),(self.original.identity,'0'*40)):
            with self.assertRaises(PermissionError):
                self.claims.qualification_status(replace(self.plan,predecessor=prior))
        with self.assertRaises(PermissionError):
            self.claims.qualification_status(replace(self.plan,
                cycles=(self.original.cycles[0],self.plan.cycles[1])))

    def test_no_recovery_while_active(self):
        self.reserve()
        plan=QualificationPlan((('3'*40,'4'*64),('5'*40,'6'*64)),(self.original.identity,'1'*40))
        with self.assertRaises(PermissionError):self.claims.qualification_status(plan)

    def test_noncurrent_or_nonamber_not_recoverable(self):
        self.fail_primary(disposition='GREEN',current=False)
        with self.assertRaises(PermissionError):self.claims.qualification_status(self.plan)

    def test_recovery_failure_no_third_program(self):
        self.fail_primary()
        r=self.reserve();self.deliver(r)
        self.assertTrue(self.claims.finish(r,receipt_commit='3'*40,
            verified_receipt=(r.cycle,r.base,r.blob),reported_disposition='AMBER',current_instruction=True))
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertEqual(self.primary,self.snapshot_original())
        self.assertIsNone(self.reserve(1))
        third=QualificationPlan((('7'*40,'8'*64),('9'*40,'a'*64)),(self.plan.identity,'3'*40))
        with self.assertRaises(PermissionError):self.claims.qualification_status(third)

    def test_recovery_stage_denial_only_stops_recovery(self):
        self.fail_primary()
        m=self.reserve()
        self.assertEqual(self.deliver(m,stage=False),'not_authorized_or_stale')
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertEqual(self.primary,self.snapshot_original())

    def test_recovery_requires_fresh_manual_claims_too(self):
        self.fail_primary()
        mission=self.reserve(qualification=None)
        self.deliver(mission)
        self.assertTrue(self.claims.finish(mission,receipt_commit='3'*40,
            verified_receipt=(mission.cycle,mission.base,mission.blob)))
        with self.assertRaises(PermissionError):self.claims.qualification_status(self.plan)


class RecoveryPolicyTests(unittest.TestCase):
    def test_root_policy_explicit_predecessor(self):
        data=original_tests.PolicyTests().data()
        data['recovery_from']={'plan_id':'a'*64,'receipt':'b'*40}
        parsed=parse_policy(json.dumps(data).encode())
        self.assertEqual(parsed.qualification.predecessor,('a'*64,'b'*40))
        original=parse_policy(json.dumps(original_tests.PolicyTests().data()).encode())
        self.assertNotEqual(parsed.qualification.identity,original.qualification.identity)
        data['recovery_from']['receipt']='bad'
        with self.assertRaises(ValueError):parse_policy(json.dumps(data).encode())
