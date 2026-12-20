import base64
import json
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import lux_native_decision as d

NOW=1700000000
EVIDENCE=b"synthetic independent evidence, no production data"


class NativeDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        path=Path(cls.tmp.name)
        cls.key=path/"sign.pem"
        cls.other=path/"other.pem"
        for key in (cls.key,cls.other):
            subprocess.run(["/usr/bin/openssl","genpkey","-algorithm","ED25519","-out",str(key)],
                           check=True,capture_output=True)
        cls.public=subprocess.check_output(["/usr/bin/openssl","pkey","-in",str(cls.key),
                                            "-pubout","-outform","DER"])
        cls.key_id=d.sha(cls.public)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.s=d.ClaimSnapshot("1"*64,0,"mission-"+"2"*32,"3"*40,"4"*40,"5"*64,
                               "6"*40,"7"*64,d.sha(EVIDENCE),"9"*64,13,0,0,"GREEN",True)
        self.g=self.grant(self.s)

    def grant(self,s, nonce="a"*64, expires=NOW+120):
        return d.grant_document(s,nonce,NOW,expires,self.key_id)

    def sign(self,decision="accepted", **kwargs):
        opts=dict(reviewed_snapshot=self.s, independently_reviewed_evidence=EVIDENCE,
                  public=self.public,pinned_key_id=self.key_id,private_path=self.key,
                  now=NOW+1,decision=decision)
        opts.update(kwargs)
        return d.sign_reviewed(self.g,**opts)

    def verify(self,e,**kwargs):
        opts=dict(trusted_grant=self.g,current_snapshot=self.s,public=self.public,
                  pinned_key_id=self.key_id,now=NOW+1)
        opts.update(kwargs)
        return d.verify(e,**opts)

    def test_roundtrip(self):
        e=self.sign()
        result=self.verify(e)
        self.assertEqual(result.snapshot,self.s)
        self.assertEqual(result.decision,"accepted")
        self.assertEqual(result.envelope_sha256,d.sha(e))
        self.assertEqual(result.grant_sha256,d.sha(self.g))

    def test_rejection(self):
        self.assertEqual(self.verify(self.sign("rejected")).decision,"rejected")

    def test_wrong_signing_key(self):
        with self.assertRaises(d.Refused): self.sign(private_path=self.other)

    def test_wrong_pinned_key(self):
        with self.assertRaises(d.Refused): self.verify(self.sign(),pinned_key_id="0"*64)

    def test_wrong_evidence(self):
        with self.assertRaises(d.Refused): self.sign(independently_reviewed_evidence=b"other")

    def test_modified_signing_decision(self):
        e=json.loads(self.sign())
        e["body"]["decision"]="rejected"
        with self.assertRaises(d.Refused): self.verify(d.canonical(e))

    def test_mutated_signature(self):
        e=json.loads(self.sign())
        sig=bytearray(base64.b64decode(e["signature"]))
        sig[0]^=1
        e["signature"]=base64.b64encode(sig).decode()
        with self.assertRaises(d.Refused): self.verify(d.canonical(e))

    def test_wrong_domain(self):
        body=json.loads(self.sign())["body"]
        p=Path(self.tmp.name)/"test-domain"
        p.write_bytes(b"RYZ3N-LUX-WATCHER-QUALIFICATION/1\0"+d.canonical(body))
        sig=subprocess.check_output(["/usr/bin/openssl","pkeyutl","-sign","-inkey",str(self.key),
                                     "-rawin","-in",str(p)])
        with self.assertRaises(d.Refused):
            self.verify(d.canonical({"body":body,"signature":base64.b64encode(sig).decode()}))

    def test_ack_only_not_accepted(self):
        with self.assertRaises(d.Refused): self.sign("ACK_TEST_ONLY")

    def test_exact_fresh_snapshot(self):
        e=self.sign()
        changes={"plan_id":"0"*64,"ordinal":1,"cycle":"mission-"+"0"*32,"base":"0"*40,
                 "blob":"0"*40,"digest":"0"*64,"receipt":"0"*40,"report_sha256":"0"*64,
                 "evidence_sha256":"0"*64,"route_sha256":"0"*64,"runtime_epoch":14,
                 "stop_epoch":1,"native_epoch":1,"reported_disposition":"AMBER"}
        for k,v in changes.items():
            with self.subTest(field=k),self.assertRaises(d.Refused):
                self.verify(e,current_snapshot=replace(self.s,**{k:v}))

    def test_wrong_nonce_and_grant(self):
        with self.assertRaises(d.Refused):
            self.verify(self.sign(),trusted_grant=self.grant(self.s,nonce="b"*64))

    def test_time_bounds(self):
        e=self.sign()
        for now in (NOW-1,NOW+120,NOW+121,True):
            with self.subTest(now=now),self.assertRaises(d.Refused):
                self.verify(e,now=now)
        with self.assertRaises(d.Refused): self.grant(self.s,expires=NOW+7201)

    def test_amber_acceptance_refused(self):
        self.s=replace(self.s,reported_disposition="AMBER")
        self.g=self.grant(self.s)
        with self.assertRaises(d.Refused): self.sign()
        self.assertEqual(self.verify(self.sign("rejected")).decision,"rejected")

    def test_historical_and_bool_fences(self):
        for changes in ({"current_instruction":False},{"runtime_epoch":True},{"ordinal":False}):
            with self.subTest(changes=changes),self.assertRaises(d.Refused):
                replace(self.s,**changes)

    def test_duplicate_and_noncanonical(self):
        e=self.sign()
        for raw in (e+b"\n",b'{"body":{},"body":{},"signature":""}',b"x"*16385):
            with self.subTest(size=len(raw)),self.assertRaises(d.Refused): self.verify(raw)

    def test_untrusted_approval_without_signature(self):
        e=json.loads(self.sign())
        e["signature"]=base64.b64encode(b"0"*64).decode()
        with self.assertRaises(d.Refused): self.verify(d.canonical(e))

    def test_native_mapping_and_other_plan(self):
        from autobridge_native_ingress import QualificationPlan
        plan=QualificationPlan(((self.s.blob,self.s.digest),("c"*40,"d"*64)))
        self.s=replace(self.s,plan_id=plan.identity)
        self.g=self.grant(self.s)
        signed=self.verify(self.sign())
        native=signed.native_acceptance(plan)
        self.assertEqual((native.cycle,native.base,native.blob,native.digest,native.receipt,native.decision),
                         (self.s.cycle,self.s.base,self.s.blob,self.s.digest,self.s.receipt,"accepted"))
        different=QualificationPlan(((self.s.blob,self.s.digest),("e"*40,"f"*64)))
        with self.assertRaises(d.Refused): signed.native_acceptance(different)


if __name__=="__main__":
    unittest.main()
