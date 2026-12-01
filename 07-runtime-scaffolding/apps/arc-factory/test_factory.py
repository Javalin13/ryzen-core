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
    def test_runtime_components_inherited_without_deployment_claim(self):
        a=build(self.req)
        catalog=json.loads(a["runtime/runtime-components.json"])
        self.assertFalse(catalog["activation"]["live_provisioning_allowed"])
        self.assertFalse(catalog["activation"]["target_achieved"])
        self.assertIn("session_policy_upgrade",{x["id"] for x in catalog["components"]})
        namespace={}
        exec(compile(a["runtime/components/session_policy.py"],"session_policy.py","exec"),namespace)
        decision=namespace["requires_new_session"]
        error=namespace["RESUME_POLICY_REFUSAL"]+" -t/--toolsets differs"
        self.assertTrue(decision(2,error,True))
        self.assertFalse(decision(0,error,True))
        self.assertFalse(decision(2,error,False))
        self.assertFalse(decision(2,"unknown toolset",True))
        self.assertFalse(decision(2,"provider timeout",True))
        self.assertFalse(decision(2,namespace["RESUME_POLICY_REFUSAL"]+" --model",True))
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
