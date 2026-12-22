"""Offline tests of the exact native producer-identity binding only."""
import json
import unittest
from lux_native_examiner import EvidenceRefused, sha
from lux_admission_examiner import reviewed_automation_identity, verify_automation_identity

CYCLE="mission-"+"1"*32
ROUTE="synthetic:route"

def raw(identity, owner="unreviewed-owner"):
    return json.dumps({"native_text_v1":{"automation":{"identity":identity,"owner":owner}}})

class AutomationIdentityTests(unittest.TestCase):
    def verify(self,p):
        return verify_automation_identity(p,route_key=ROUTE,cycle=CYCLE)

    def test_exact_native_identity(self):
        identity=reviewed_automation_identity(ROUTE,CYCLE)
        self.assertEqual(self.verify(raw(identity)),sha(identity))

    def test_wrong_route(self):
        with self.assertRaises(EvidenceRefused):
            self.verify(raw(reviewed_automation_identity("different",CYCLE)))

    def test_wrong_cycle(self):
        with self.assertRaises(EvidenceRefused):
            self.verify(raw(reviewed_automation_identity(ROUTE,"mission-"+"2"*32)))

    def test_wrong_producer(self):
        with self.assertRaises(EvidenceRefused):
            self.verify(raw(json.dumps(["other",ROUTE,CYCLE],separators=(",",":"))))

    def test_noncanonical_encoding(self):
        with self.assertRaises(EvidenceRefused):
            self.verify(raw(json.dumps(["ryz3n-autowake",ROUTE,CYCLE])))

    def test_model_text_not_native_identity(self):
        with self.assertRaises(EvidenceRefused):
            self.verify(json.dumps({"text":reviewed_automation_identity(ROUTE,CYCLE)}))

    def test_duplicate_identity_refused(self):
        with self.assertRaises(EvidenceRefused):
            self.verify('{"native_text_v1":{"automation":{"identity":"a","identity":"b"}}}')


# Full admission verification is separate from the identity-only primitive.
import copy
import hashlib
import sqlite3
from dataclasses import replace
from lux_admission_examiner import (ReviewedAdmission, canonical_digest,
    native_fingerprint, retry_input, verify_admission)

TARGET="synthetic-owner"
AID="a"*32
PROMPT="Reviewed mission instruction — naïve text"
SOURCE={"platform":"telegram","user_id":"synthetic"}
PROVENANCE={"platform":"telegram","runtime_home":"fixture"}
IDENTITY=reviewed_automation_identity(ROUTE,CYCLE)
PAYLOAD={"text":PROMPT,"native_text_v1":{"route":ROUTE,
    "timestamp":"1970-01-01T00:00:00+00:00","event":{"message_id":IDENTITY},
    "automation":{"identity":IDENTITY,"owner":TARGET},"source":SOURCE,"provenance":PROVENANCE}}
EXPECTED=ReviewedAdmission(ROUTE,CYCLE,TARGET,AID,1,14,94,"fixture-completed",
    sha(PROMPT),canonical_digest(SOURCE),canonical_digest(PROVENANCE))


class AdmissionProofTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE session_admissions(seq INTEGER,admission_id TEXT,
            request_id TEXT,principal_id TEXT,target_session_id TEXT,lineage_json TEXT,
            payload_json TEXT,payload_digest TEXT,intent TEXT,status TEXT,outcome TEXT,
            owner_epoch INTEGER,generation INTEGER)""")

    def insert(self,payload=None,**changes):
        p=copy.deepcopy(PAYLOAD) if payload is None else payload
        data={"seq":1,"admission_id":AID,"request_id":IDENTITY,
              "principal_id":"automation:"+ROUTE,"target_session_id":TARGET,
              "lineage_json":json.dumps([TARGET]),"payload_json":json.dumps(p),
              "payload_digest":native_fingerprint(TARGET,p,"queue"),
              "intent":"queue","status":"terminal","outcome":"fixture-completed",
              "owner_epoch":14,"generation":94}|changes
        self.db.execute("INSERT INTO session_admissions VALUES ("+",".join("?" for _ in data)+")",
                        tuple(data.values()))
        return data

    def verify(self,reviewed=EXPECTED):
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        self.db.execute("BEGIN")
        return verify_admission(self.db,reviewed)

    def test_exact_native_fingerprint_with_real_unicode_contract(self):
        d=self.insert()
        expected=hashlib.sha256(json.dumps({"target":TARGET,"payload":{"input":PAYLOAD,"intent":"queue"}},
            ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8",errors="surrogatepass")).hexdigest()
        self.assertEqual(self.verify().fingerprint,expected)
        self.assertNotEqual(expected,sha(d["payload_json"]))

    def test_retry_client_stamp_excluded_only(self):
        p=copy.deepcopy(PAYLOAD)
        stamped=p|{"surface_v1":{"client":"connection-a"}}
        self.assertEqual(retry_input(stamped),p)
        self.assertEqual(native_fingerprint(TARGET,stamped,"queue"),native_fingerprint(TARGET,p,"queue"))
        self.assertEqual(stamped["surface_v1"],{"client":"connection-a"})
        extra=p|{"surface_v1":{"client":"a","other":1}}
        self.assertEqual(retry_input(extra)["surface_v1"],{"other":1})
        self.assertNotEqual(native_fingerprint(TARGET,extra,"queue"),native_fingerprint(TARGET,p,"queue"))

    def test_surrogatepass_contract(self):
        payload={"text":"\ud800"}
        expected=hashlib.sha256(json.dumps({"target":TARGET,"payload":{"input":payload,"intent":"queue"}},
            ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8",errors="surrogatepass")).hexdigest()
        self.assertEqual(native_fingerprint(TARGET,payload,"queue"),expected)

    def test_target_and_intent_are_in_digest(self):
        self.assertNotEqual(native_fingerprint("different",PAYLOAD,"queue"),native_fingerprint(TARGET,PAYLOAD,"queue"))
        self.assertNotEqual(native_fingerprint(TARGET,PAYLOAD,"steer"),native_fingerprint(TARGET,PAYLOAD,"queue"))

    def test_wrong_raw_digest(self):
        self.insert(payload_digest=sha(json.dumps(PAYLOAD)))
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_duplicate_request(self):
        self.insert();self.insert(seq=2,principal_id="automation:other")
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_principal(self):
        self.insert(principal_id="automation:other")
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_admission_stamp(self):
        self.insert(admission_id="b"*32)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_sequence(self):
        self.insert(seq=2)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_generation(self):
        self.insert(generation=95)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_epoch(self):
        self.insert(owner_epoch=15)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_target(self):
        self.insert(target_session_id="other-owner")
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_lineage(self):
        self.insert(lineage_json=json.dumps(["different",TARGET]))
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_not_terminal(self):
        self.insert(status="started")
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_outcome(self):
        self.insert(outcome="fixture-failed")
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_intent(self):
        self.insert(intent="steer",payload_digest=native_fingerprint(TARGET,PAYLOAD,"steer"))
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_prompt_tampering_with_valid_recomputed_digest(self):
        self.insert(PAYLOAD|{"text":"different prompt"})
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_surface_stamp_not_approved_for_native_canary(self):
        self.insert(PAYLOAD|{"surface_v1":{"client":"a"}})
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_event_with_valid_recomputed_digest(self):
        p=copy.deepcopy(PAYLOAD);p["native_text_v1"]["event"]["message_id"]="other"
        self.insert(p)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_owner_with_valid_recomputed_digest(self):
        p=copy.deepcopy(PAYLOAD);p["native_text_v1"]["automation"]["owner"]="other"
        self.insert(p)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_route_with_valid_recomputed_digest(self):
        p=copy.deepcopy(PAYLOAD);p["native_text_v1"]["route"]="other"
        self.insert(p)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_wrong_timestamp_with_valid_recomputed_digest(self):
        p=copy.deepcopy(PAYLOAD);p["native_text_v1"]["timestamp"]="2026-12-22"
        self.insert(p)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_source_tampering_with_valid_recomputed_digest(self):
        p=copy.deepcopy(PAYLOAD);p["native_text_v1"]["source"]["user_id"]="other"
        self.insert(p)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_provenance_tampering_with_valid_recomputed_digest(self):
        p=copy.deepcopy(PAYLOAD);p["native_text_v1"]["provenance"]["runtime_home"]="other"
        self.insert(p)
        with self.assertRaises(EvidenceRefused):self.verify()

    def test_no_query_only_snapshot(self):
        self.insert()
        with self.assertRaises(EvidenceRefused):verify_admission(self.db,EXPECTED)

    def test_admission_and_terminal_same_snapshot(self):
        from lux_native_examiner import ReviewedProbe, arguments_sha256
        from lux_admission_examiner import verify_admission_and_terminal
        row=self.insert()
        self.db.executescript("""
            CREATE TABLE sessions(id TEXT,parent_session_id TEXT);
            CREATE TABLE messages(id INTEGER,session_id TEXT,role TEXT,tool_call_id TEXT,
                tool_name TEXT,content TEXT,tool_calls TEXT);
        """)
        self.db.execute("INSERT INTO sessions VALUES(?,NULL)",(TARGET,))
        args={"command":"fixture"}
        output="LUX_NATIVE_TEST_MARKER\nPASS\n"
        call=json.dumps([{"id":"call-id","function":{"name":"terminal","arguments":args}}])
        result=json.dumps({"exit_code":0,"output":output})
        self.db.execute("INSERT INTO messages VALUES(1,?,'assistant',NULL,NULL,NULL,?)",(TARGET,call))
        self.db.execute("INSERT INTO messages VALUES(2,?,'tool','call-id','terminal',?,NULL)",(TARGET,result))
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        self.db.execute("BEGIN")
        probe=ReviewedProbe("LUX_NATIVE_TEST_MARKER",sha(args["command"]),arguments_sha256(args),output)
        proof=verify_admission_and_terminal(self.db,EXPECTED,probe)
        self.assertEqual(proof,{"tool_message_id":2,"tool_call_sha256":sha(call),
            "command_sha256":sha(args["command"]),"tool_result_sha256":sha(result),
            "admission_payload_sha256":sha(row["payload_json"])})
