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
