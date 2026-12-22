"""Synthetic composition only; never grants authority or reads VPS state."""
from dataclasses import replace
import json
import unittest

from autobridge_auto_host import CanaryPolicy
from autobridge_native_ingress import PinnedMission,SignedQualificationPlan
from master_alignment_guard import Snapshot
from lux_native_examiner import EvidenceRefused,ReviewedProbe,arguments_sha256,sha
from lux_native_proof import ReviewedEvidence,derive_evidence_summary
from lux_receipt_examiner import ReceiptObservation,git_blob
import test_lux_admission_examiner as af
import test_lux_receipt_examiner as rf

ARGS={"command":"fixture"}
OUTPUT="LUX_NATIVE_TEST_MARKER\nPASS\n"
PROBE=ReviewedProbe("LUX_NATIVE_TEST_MARKER",sha(ARGS["command"]),arguments_sha256(ARGS),OUTPUT)
MISSION=PinnedMission("3"*64,rf.BASE,git_blob(rf.DIRECTIVE),af.CYCLE)
PLAN=SignedQualificationPlan(((MISSION.blob,MISSION.digest),("6"*40,"7"*64)),key_id="8"*64)
POLICY=CanaryPolicy(MISSION.blob,af.ROUTE,af.TARGET,"14",1,2,qualification=PLAN)
REVIEW=ReviewedEvidence(POLICY,0,MISSION,rf.HEAD,replace(af.EXPECTED,expected_outcome="completed"),PROBE)


def observation(body=OUTPUT.strip(),disposition="GREEN"):
    raw=rf.receipt(m=MISSION,body=body,disposition=disposition)
    s=Snapshot(rf.HEAD,(("TO_PRIME.md",MISSION.blob),("FROM_PRIME.md",git_blob(raw))))
    return ReceiptObservation(s,s,rf.DIRECTIVE,raw,MISSION.blob,True)


class NativeCompositionTests(unittest.TestCase):
    def setUp(self):
        self.fixture=af.AdmissionProofTests()
        self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.db=self.fixture.db
        self.row=self.fixture.insert(outcome="completed")
        self.db.executescript("""
            CREATE TABLE sessions(id TEXT,parent_session_id TEXT);
            CREATE TABLE messages(id INTEGER,session_id TEXT,role TEXT,tool_call_id TEXT,
                tool_name TEXT,content TEXT,tool_calls TEXT);
        """)
        self.db.execute("INSERT INTO sessions VALUES(?,NULL)",(af.TARGET,))
        self.call=json.dumps([{"id":"call-id","function":{"name":"terminal","arguments":ARGS}}])
        self.result=json.dumps({"exit_code":0,"output":OUTPUT})
        self.db.execute("INSERT INTO messages VALUES(1,?,'assistant',NULL,NULL,NULL,?)",(af.TARGET,self.call))
        self.db.execute("INSERT INTO messages VALUES(2,?,'tool','call-id','terminal',?,NULL)",(af.TARGET,self.result))

    def prove(self,review=REVIEW,obs=None):
        self.db.commit();self.db.execute("PRAGMA query_only=ON");self.db.execute("BEGIN")
        return derive_evidence_summary(self.db,review,observation() if obs is None else obs)

    def test_exact_three_proof_summary(self):
        summary=json.loads(self.prove())
        self.assertEqual(summary["claim"]["plan_id"],PLAN.identity)
        self.assertEqual(summary["claim"]["receipt"],rf.HEAD)
        self.assertEqual(summary["claim"]["reported_disposition"],"GREEN")
        self.assertEqual(summary["native"],{"tool_message_id":2,"tool_call_sha256":sha(self.call),
            "command_sha256":PROBE.command_sha256,"tool_result_sha256":sha(self.result),
            "admission_payload_sha256":sha(self.row["payload_json"])})
        self.assertNotIn(af.TARGET,json.dumps(summary))
        self.assertNotIn(af.ROUTE,json.dumps(summary))

    def test_wrong_plan_slot(self):
        with self.assertRaises(EvidenceRefused):replace(REVIEW,ordinal=1)

    def test_wrong_route(self):
        with self.assertRaises(EvidenceRefused):replace(REVIEW,policy=replace(POLICY,route="other"))

    def test_wrong_epoch(self):
        with self.assertRaises(EvidenceRefused):replace(REVIEW,policy=replace(POLICY,runtime_epoch="15"))

    def test_receipt_report_must_equal_reviewed_output(self):
        with self.assertRaises(EvidenceRefused):self.prove(obs=observation(body="unreviewed"))

    def test_amber_never_grants_green(self):
        with self.assertRaises(EvidenceRefused):self.prove(obs=observation(disposition="AMBER"))

    def test_bad_admission_blocks_summary(self):
        self.db.execute("UPDATE session_admissions SET payload_digest=?",("0"*64,))
        with self.assertRaises(EvidenceRefused):self.prove()

    def test_bad_terminal_blocks_summary(self):
        self.db.execute("UPDATE messages SET content=? WHERE role='tool'",
                        (json.dumps({"exit_code":0,"output":OUTPUT+"fabricated"}),))
        with self.assertRaises(EvidenceRefused):self.prove()


    def test_terminal_failure_expected_outcome_cannot_qualify_green(self):
        with self.assertRaises(EvidenceRefused):
            replace(REVIEW,admission=replace(REVIEW.admission,expected_outcome="failed"))

    def test_actual_terminal_failure_blocks_green(self):
        self.db.execute("UPDATE session_admissions SET outcome='failed'")
        with self.assertRaises(EvidenceRefused):self.prove()
