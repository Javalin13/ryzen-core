import hashlib
import json
import unittest
from inspect_native_admission_contract import relation,digest_candidates,CYCLE


class ContractInspectorTests(unittest.TestCase):
    def test_exact_or_known_automation_relation_only(self):
        self.assertEqual(relation(CYCLE),"exact-cycle")
        self.assertEqual(relation("ryz3n-autowake:"+CYCLE),"ryz3n-autowake:<cycle>")
        self.assertEqual(relation("private-route-"+CYCLE),"cycle-embedded-other-format")
        self.assertEqual(relation("private-principal"),"does-not-contain-cycle")

    def test_raw_and_sorted_compact_comparison(self):
        raw='{"b": 2, "a": 1}'
        payload=json.loads(raw)
        digest=hashlib.sha256(b'{"a":1,"b":2}').hexdigest()
        result=digest_candidates(raw,payload,digest)
        self.assertFalse(result["raw_sha256_matches"])
        self.assertIn({"sort_keys":True,"compact":True,"ensure_ascii":True},result["json_sha256_matches"])

    def test_no_digest_match_has_no_inferred_algorithm(self):
        result=digest_candidates("{}",{},"0"*64)
        self.assertEqual(result,{"raw_sha256_matches":False,"json_sha256_matches":[]})
