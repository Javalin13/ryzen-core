"""Offline composition tests: native DB -> root grant -> private decision -> LUX -> host."""
import asyncio
from dataclasses import replace
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import lux_native_handoff as handoff
from lux_native_decision import Refused,canonical,parse,sha,verify
import autobridge_auto_host as host
from autobridge_native_ingress import SignedQualificationPlan
from master_alignment_guard import Snapshot
import test_signed_native_ledger as ledger_tests
PAIRS=ledger_tests.PAIRS


class HandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ledger_tests.SignedLedgerTests.setUpClass()
        cls.private=ledger_tests.SignedLedgerTests.private
        cls.public=ledger_tests.SignedLedgerTests.public
        cls.key_id=ledger_tests.SignedLedgerTests.key_id

    @classmethod
    def tearDownClass(cls):
        ledger_tests.SignedLedgerTests.tearDownClass()

    def setUp(self):
        self.fixture=ledger_tests.SignedLedgerTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.claims=self.fixture.claims
        self.plan=self.fixture.plan
        self.policy=host.CanaryPolicy(PAIRS[0][0],"synthetic-route","synthetic-session","13",0,0,
                                      qualification=self.plan)
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.state=Path(folder.name)
        self.ledger=self.state/"signer.sqlite3"
        self.now=int(time.time())
        self.route=(object(),object(),SimpleNamespace(chat_id="synthetic",user_id="synthetic"))
        self.runner=object()

    def bundle(self,i,m,r,nonce=None):
        fields=dict(plan_id=self.plan.identity,ordinal=i,cycle=m.cycle,base=m.base,blob=m.blob,digest=m.digest,
                    receipt=r,report_sha256="a"*64,route_sha256=handoff.route_hash(self.policy),
                    runtime_epoch=13,stop_epoch=0,native_epoch=0,reported_disposition="GREEN",current_instruction=True)
        native=dict(tool_message_id=123,admission_payload_sha256="b"*64,tool_call_sha256="c"*64,
                    command_sha256="d"*64,tool_result_sha256="e"*64)
        evidence=handoff.evidence_document(fields,"f"*40,native)
        raw=handoff.encode_bundle(evidence,nonce or ("1" if i==0 else "2")*64,
                                  self.now,self.now+300,self.key_id)
        return handoff.decode_bundle(raw,self.public,plan_id=self.plan.identity,ordinal=i,key_id=self.key_id,now=self.now)

    def signer(self,b,decision="accepted",fetch=None,refresh=None):
        return handoff.sign_once(self.ledger,bundle=b,
             fetch=fetch or (lambda _:("1"*40,handoff.request(b,decision))),
             refresh=refresh or (lambda:b),private=self.private,clock=lambda:self.now)

    def apply(self,b,env,*,observed=None,route=None,policy=None):
        snap=observed or Snapshot(b.snapshot.receipt,(("TO_PRIME.md",b.snapshot.blob),("FROM_PRIME.md",b.receipt_blob)))
        with patch.object(host,"bound_route",return_value=route if route is not None else self.route),\
             patch.object(host,"read_policy",return_value=self.policy if policy is None else policy),\
             patch.object(handoff,"read_root_bundle",return_value=b),\
             patch.object(handoff,"read_envelope",return_value=env),\
             patch("master_alignment_guard.capture",return_value=snap):
            return asyncio.run(host.consume_signed(self.runner,self.policy,self.claims,"synthetic-repo"))

    def test_end_to_end_two_exact_signed_native_slots(self):
        for i in (0,1):
            m,r=self.fixture.close(i)
            b=self.bundle(i,m,r)
            env=self.signer(b)
            self.assertEqual(self.apply(b,env),"lux_signed_decision_accepted")
            self.assertEqual(self.claims.qualification_status(self.plan),("ready",1) if i==0 else ("complete",None))
        self.assertEqual(self.fixture.count(),2)
        self.assertEqual(self.fixture.history(),self.fixture.legacy)

    def test_tick_consumes_signed_without_dispatching_next(self):
        import sys,types
        m,r=self.fixture.close();b=self.bundle(0,m,r);env=self.signer(b)
        dispatcher=types.ModuleType("dispatch_freshness");dispatcher.REPO="fixture"
        snap=Snapshot(r,(("TO_PRIME.md",m.blob),("FROM_PRIME.md",b.receipt_blob)))
        with patch.dict(sys.modules,{"dispatch_freshness":dispatcher}),\
             patch.object(host,"read_policy",return_value=self.policy),\
             patch.object(host,"open_claims",return_value=self.claims),\
             patch.object(host,"bound_route",return_value=self.route),\
             patch.object(handoff,"check_host_boundary") as boundary,\
             patch.object(handoff,"read_root_bundle",return_value=b),\
             patch.object(handoff,"read_envelope",return_value=env),\
             patch("master_alignment_guard.capture",return_value=snap),\
             patch.object(host,"observe_master_wake") as wake:
            self.assertEqual(asyncio.run(host.tick(self.runner)),"lux_signed_decision_accepted")
            boundary.assert_called_once_with(self.key_id)
            wake.assert_not_called()
        self.assertEqual(self.claims.qualification_status(self.plan),("ready",1))

    def test_disabled_tick_ignores_signed_handoff(self):
        import sys,types
        with patch.dict(sys.modules,{"dispatch_freshness":types.ModuleType("dispatch_freshness")}),\
             patch.object(host,"read_policy",return_value=None),\
             patch.object(handoff,"check_host_boundary") as boundary,\
             patch.object(host,"open_claims") as claims:
            self.assertEqual(asyncio.run(host.tick(self.runner)),"disabled")
            boundary.assert_not_called();claims.assert_not_called()

    def test_signing_is_idempotent_after_reopen(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r)
        first=self.signer(b)
        def no_fetch(_):raise AssertionError("spent nonce fetched again")
        self.assertEqual(first,self.signer(b,fetch=no_fetch))
        different=self.bundle(0,m,r,nonce="9"*64)
        with self.assertRaises(Refused):self.signer(different)

    def test_private_request_must_match_grant(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r)
        req=parse(handoff.request(b,"accepted"));req["evidence_sha256"]="0"*64
        with self.assertRaises(Refused):
            self.signer(b,fetch=lambda _:("1"*40,canonical(req)))
        with self.assertRaises(Refused):
            self.signer(b,fetch=lambda _:("1"*40,b'{"decision":"ACK_TEST_ONLY"}'))
        self.assertEqual(self.fixture.count(),0)

    def test_changed_root_grant_refuses_signing(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r)
        with self.assertRaises(Refused):self.signer(b,refresh=lambda:None)

    def test_lux_rejection_fail_stops_native_slot(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r)
        env=self.signer(b,"rejected")
        self.assertEqual(self.apply(b,env),"lux_signed_decision_rejected")
        self.assertEqual(self.claims.qualification_status(self.plan),("failed",None))
        self.assertIsNone(self.fixture.reserve(1))

    def test_current_git_must_be_exact_receipt_head(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r);env=self.signer(b)
        for obs in (Snapshot("0"*40,(("TO_PRIME.md",m.blob),("FROM_PRIME.md",b.receipt_blob))),
                    Snapshot(r,(("TO_PRIME.md","0"*40),("FROM_PRIME.md",b.receipt_blob))),
                    Snapshot(r,(("TO_PRIME.md",m.blob),("FROM_PRIME.md","0"*40)))):
            with self.assertRaises(PermissionError):self.apply(b,env,observed=obs)
        self.assertEqual(self.fixture.count(),0)

    def test_policy_change_stops_atomic_acceptance(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r);env=self.signer(b)
        with self.assertRaises(PermissionError):
            self.apply(b,env,policy=replace(self.policy,stop_epoch=1))
        self.assertEqual(self.fixture.count(),0)

    def test_grant_and_envelope_pending_no_acceptance(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r)
        with patch.object(host,"bound_route",return_value=self.route),patch.object(handoff,"read_root_bundle",return_value=None):
            self.assertEqual(asyncio.run(host.consume_signed(self.runner,self.policy,self.claims,"repo")),"lux_root_grant_pending")
        self.assertEqual(self.apply(b,None),"lux_signed_decision_pending")
        self.assertEqual(self.fixture.count(),0)

    def test_bundle_rejects_mismatched_expired_or_changed_evidence(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r)
        raw=handoff.encode_bundle(b.evidence,b.nonce,self.now,self.now+300,self.key_id)
        kw=dict(plan_id=self.plan.identity,ordinal=0,key_id=self.key_id,now=self.now)
        for changes in ({"ordinal":1},{"key_id":"0"*64},{"now":self.now+300}):
            with self.assertRaises(Refused):handoff.decode_bundle(raw,self.public,**(kw|changes))
        doc=parse(raw);doc["evidence"]["native"]["tool_message_id"]=124
        with self.assertRaises(Refused):handoff.decode_bundle(canonical(doc),self.public,**kw)

    def test_immutable_outbox_no_replacement_or_symlink(self):
        import os
        target=self.state/"response.json"
        handoff._immutable_write(target,b"exact",0o444,os.geteuid())
        handoff._immutable_write(target,b"exact",0o444,os.geteuid())
        with self.assertRaises(Refused):handoff._immutable_write(target,b"changed",0o444,os.geteuid())
        link=self.state/"link";link.symlink_to(target)
        with self.assertRaises(OSError):handoff._read(link,os.geteuid())

    def test_policy_signed_format_no_unsigned_decision(self):
        data=dict(enabled=True,scope="reviewed-signed-read-only-canary",blob=PAIRS[0][0],
                  route="r",session="s",runtime_epoch="13",stop_epoch=0,native_epoch=0,
                  qualification=[dict(blob=b,active_digest=d) for b,d in PAIRS],acceptances=[],
                  lux_key_id=handoff.KEY_ID)
        policy=host.parse_policy(canonical(data))
        self.assertIsInstance(policy.qualification,SignedQualificationPlan)
        for changes in ({"lux_key_id":"0"*64},{"acceptances":[{}]},{"scope":"reviewed-read-only-canary"},
                        {"runtime_epoch":"not-an-int"},{"recovery_from":{}}):
            with self.assertRaises((ValueError,PermissionError)):
                host.parse_policy(canonical(data|changes))

    def test_signed_slot_b_cannot_sign_before_a(self):
        m,r=self.fixture.close()
        # A separate synthetic B-shaped request cannot be signed first.
        b=self.bundle(1,m,r)
        with self.assertRaises(Refused):self.signer(b)

    def test_unsigned_outbox_rejected(self):
        m,r=self.fixture.close();b=self.bundle(0,m,r)
        with self.assertRaises(Refused):self.apply(b,b'{}')
        self.assertEqual(self.fixture.count(),0)


if __name__=="__main__":unittest.main()
