import copy
import hashlib
import json
import unittest
from factory import build, load, Path

class FactoryTests(unittest.TestCase):
    def setUp(self):
        self.req=load(Path(__file__).with_name("example-request.json"))
    def test_repeatable_and_unprovisioned(self):
        a=build(self.req)
        self.assertEqual(a,build(self.req))
        m=json.loads(a["FACTORY-BIRTH-MANIFEST.json"])
        self.assertEqual(m["factory_contract_version"],"1.5")
        self.assertEqual(m["first_contact_activation"]["status"],"pre_runtime")
        self.assertIsNone(m["runtime"]["model_capacity_pool"])
        self.assertFalse(m["maturity"]["verified"])
        for path,sha in json.loads(a["runtime/runtime-source-manifest.json"])["files"].items():
            self.assertEqual(hashlib.sha256(a[path]).hexdigest(),sha)
    def test_owner_discovery_inherited(self):
        a=build(self.req)
        contract=a["onboarding/OWNER-DISCOVERY-AND-DESIRE.md"].decode("utf-8")
        self.assertIn("Owner desire discovery",contract)
        self.assertIn("existing corresponding Brain",contract)
        self.assertIn("OWNER-DISCOVERY-AND-DESIRE.md",a["onboarding/FIRST-CONTACT.md"].decode("utf-8"))
        self.assertIn("OWNER-DISCOVERY-AND-DESIRE.md",a["runtime/README.md"].decode("utf-8"))
    def test_no_public_customer_repo(self):
        self.req["repository"]["visibility"]="public"
        with self.assertRaises(ValueError): build(self.req)
    def test_no_inherited_binding(self):
        self.req["owner"]["binding_state"]="bound"
        with self.assertRaises(ValueError): build(self.req)
    def test_no_paid_side_effect(self):
        self.req["side_effect_policy"]["paid_provider_purchase_authorized"]=True
        with self.assertRaises(ValueError): build(self.req)
    def test_no_path_traversal(self):
        self.req["repository"]["existing_repository"]="../other"
        with self.assertRaises(ValueError): build(self.req)
if __name__=="__main__":
    unittest.main()
