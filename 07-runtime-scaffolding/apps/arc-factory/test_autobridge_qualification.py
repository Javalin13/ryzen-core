"""M01 bounded qualification: actual SQLite; no live Git, dispatch, or policy."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from autobridge_native_ingress import (
    NativeWakeClaims, QualificationAcceptance, QualificationPlan, deliver_once)
from autobridge_wake import ConsumeWake, DirectiveRevision
from autobridge_auto_host import parse_policy


class QualificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'claims.db'
        self.claims = NativeWakeClaims(self.path)
        self.plan = QualificationPlan((('b'*40,'c'*64),('d'*40,'e'*64)))

    def reserve(self, ordinal=0, **changes):
        blob,digest=self.plan.cycles[ordinal]
        base=('a' if ordinal==0 else 'f')*40
        wake=ConsumeWake('Javalin13/ryzen-core','master',base,blob)
        revision=DirectiveRevision(base,blob,digest)
        facts=dict(authenticated=True,actionable=True,is_ancestor=True,
                   observed_wake_blob=blob,observed_wake_active_digest=digest,
                   qualification=self.plan)
        facts.update(changes)
        return self.claims.reserve(wake,revision,'',**facts)

    def deliver(self, mission, *, stage=True, admit=True):
        async def stage_fn(m): return stage
        async def admit_fn(m): return admit
        return asyncio.run(deliver_once(self.claims,mission,
                           stage_and_authorize=stage_fn,native_admit=admit_fn))

    def close(self, mission, ordinal=0, *, disposition='GREEN', current=True):
        receipt=('1' if ordinal==0 else '2')*40
        self.assertTrue(self.claims.finish(mission,receipt_commit=receipt,
            verified_receipt=(mission.cycle,mission.base,mission.blob),
            reported_disposition=disposition,current_instruction=current))
        return QualificationAcceptance(mission.cycle,mission.base,mission.blob,
                                       mission.digest,receipt,'accepted')

    def test_strict_distinct_plan(self):
        for cycles in ((), (self.plan.cycles[0],)*2,
                       (self.plan.cycles[0],('d'*40,'c'*64)),
                       (self.plan.cycles[0],('b'*40,'e'*64)),
                       (('bad','c'*64),self.plan.cycles[1])):
            with self.subTest(cycles=cycles), self.assertRaises(ValueError):
                QualificationPlan(cycles)

    def test_order_and_no_reset_or_replay_across_restarts(self):
        self.assertIsNone(self.reserve(1))
        self.assertEqual(self.claims.qualification_status(self.plan),('ready',0))
        first=self.reserve()
        self.assertIsNone(self.reserve(qualification=None))
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.reserve(),first)
        with self.assertRaises(PermissionError):
            self.reserve(qualification=QualificationPlan(tuple(reversed(self.plan.cycles))))
        self.assertEqual(self.deliver(first),'admitted_not_completed')
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve(1))
        ack1=self.close(first)
        self.assertIsNone(self.reserve(1))
        self.claims=NativeWakeClaims(self.path)
        with self.assertRaises(PermissionError):
            self.claims.accept_qualification(self.plan,replace(ack1,receipt='0'*40))
        self.assertTrue(self.claims.accept_qualification(self.plan,ack1))
        self.assertTrue(self.claims.accept_qualification(self.plan,ack1))
        self.assertIsNone(self.reserve())
        second=self.reserve(1)
        self.assertNotEqual(first.cycle,second.cycle)
        self.assertEqual(self.deliver(second),'admitted_not_completed')
        ack2=self.close(second,1)
        self.assertTrue(self.claims.accept_qualification(self.plan,ack2))
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.claims.qualification_status(self.plan),('complete',None))
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve(1))
        with self.assertRaises(PermissionError):
            self.claims.accept_qualification(self.plan,replace(ack2,decision='rejected'))

    def test_manual_claim_does_not_authorize_automatic_work(self):
        manual=self.reserve(qualification=None)
        self.assertIsNone(self.reserve())
        self.assertFalse(self.claims.owns_qualification(self.plan,manual))
        self.assertEqual(self.deliver(manual),'admitted_not_completed')
        self.assertTrue(self.claims.finish(manual,receipt_commit='1'*40,
            verified_receipt=(manual.cycle,manual.base,manual.blob)))
        self.assertEqual(self.claims.qualification_status(self.plan),('ready',0))
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve(1))

    def test_existing_receipted_manual_cycle_survives_schema_upgrade(self):
        import sqlite3
        from autobridge_wake import WakeClaims
        legacy=Path(self.path.parent)/'legacy.db'
        WakeClaims(legacy)
        with sqlite3.connect(legacy) as db:
            db.execute("INSERT INTO wake_claims VALUES (?,?,?,?,?)",
                       ('9'*64,'9'*40,'8'*40,'receipted','7'*40))
            db.execute("CREATE TABLE wake_missions (digest TEXT PRIMARY KEY, cycle TEXT NOT NULL UNIQUE)")
            db.execute("INSERT INTO wake_missions VALUES (?,?)",('9'*64,'mission-'+'9'*32))
        self.claims=NativeWakeClaims(legacy)
        self.assertEqual(self.claims.status('9'*64),('receipted','7'*40))
        self.assertEqual(self.claims.qualification_status(self.plan),('ready',0))
        self.assertIsNotNone(self.reserve())
        self.assertEqual(self.claims.status('9'*64),('receipted','7'*40))

    def test_independent_rejection_is_permanent(self):
        mission=self.reserve()
        self.deliver(mission)
        ack=self.close(mission)
        self.assertFalse(self.claims.accept_qualification(self.plan,replace(ack,decision='rejected')))
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertIsNone(self.reserve(1))
        with self.assertRaises(PermissionError):
            self.claims.accept_qualification(self.plan,ack)

    def test_non_green_receipt_is_permanent_stop(self):
        mission=self.reserve()
        self.deliver(mission)
        ack=self.close(mission,disposition='AMBER')
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertFalse(self.claims.accept_qualification(self.plan,ack))
        self.assertIsNone(self.reserve(1))

    def test_historical_green_is_permanent_stop(self):
        mission=self.reserve()
        self.deliver(mission)
        ack=self.close(mission,current=False)
        self.assertFalse(self.claims.accept_qualification(self.plan,ack))
        self.assertIsNone(self.reserve(1))

    def test_uncertain_admission_is_permanent_stop(self):
        mission=self.reserve()
        self.assertEqual(self.deliver(mission,admit=False),'admission_unconfirmed')
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve(1))
        self.assertEqual(self.claims.status(mission.digest)[0],'dispatch_started')

    def test_stage_denial_does_not_retry(self):
        mission=self.reserve()
        self.assertEqual(self.deliver(mission,stage=False),'not_authorized_or_stale')
        self.claims=NativeWakeClaims(self.path)
        self.assertEqual(self.claims.qualification_status(self.plan),('failed',None))
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve(qualification=None))

    def test_concurrent_reservations_cannot_spend_extra_slot(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            missions=list(pool.map(lambda _:self.reserve(),range(16)))
        self.assertEqual(len(set(missions)),1)
        self.assertIsNone(self.reserve(1))


class PolicyTests(unittest.TestCase):
    def data(self):
        return dict(enabled=True,scope='reviewed-read-only-canary',blob='b'*40,
                    route='route',session='session',runtime_epoch='epoch',stop_epoch=0,native_epoch=0,
                    qualification=[dict(blob='b'*40,active_digest='c'*64),
                                   dict(blob='d'*40,active_digest='e'*64)],acceptances=[])

    def test_valid_format_and_disabled(self):
        policy=parse_policy(json.dumps(self.data()).encode())
        self.assertEqual(policy.qualification.cycles,(('b'*40,'c'*64),('d'*40,'e'*64)))
        self.assertIsNone(parse_policy(json.dumps(dict(self.data(),enabled=False)).encode()))

    def test_old_policy_and_bad_plan_rejected(self):
        data=self.data(); del data['qualification']
        with self.assertRaises(ValueError):parse_policy(json.dumps(data).encode())
        data=self.data(); data['qualification'][1]=data['qualification'][0]
        with self.assertRaises(ValueError):parse_policy(json.dumps(data).encode())

    def test_wrong_anchor_or_duplicate_keys_refused(self):
        with self.assertRaises(PermissionError):
            parse_policy(json.dumps(dict(self.data(),blob='f'*40)).encode())
        with self.assertRaises(ValueError):
            parse_policy(b'{"enabled":true,"enabled":false}')

    def test_malformed_and_duplicate_acceptance_rejected(self):
        data=self.data(); data['acceptances']=[dict(decision='accepted')]
        with self.assertRaises(ValueError):parse_policy(json.dumps(data).encode())
        ack=dict(cycle='mission-'+'a'*32,base='a'*40,blob='b'*40,digest='c'*64,
                 receipt='d'*40,decision='accepted')
        data['acceptances']=[ack,ack]
        with self.assertRaises(ValueError):parse_policy(json.dumps(data).encode())


if __name__=='__main__':unittest.main()
