"""Synthetic format calibration tests; no live data."""
import json
import unittest
from calibrate_native_examiner import locate, keys, identifier

class CalibrationShapeTests(unittest.TestCase):
    def test_exact_and_embedded_locations_without_raw_values(self):
        value="mission-1234567890"
        payload={"native_text_v1":{"automation":{"request_id":value},"text":"prefix "+value,
                                  "secret":"DO_NOT_EMIT_ME"}}
        result=locate(payload,{"cycle":value})
        self.assertEqual(result,[{"identifier":"cycle","path":"$.native_text_v1.automation.request_id","match":"exact"},
                                 {"identifier":"cycle","path":"$.native_text_v1.text","match":"embedded"}])
        self.assertNotIn(value,json.dumps(result))
        self.assertNotIn("DO_NOT_EMIT_ME",json.dumps(result))

    def test_non_identifier_keys_are_redacted(self):
        self.assertEqual(identifier("some private route:123"),"<redacted-key>")
        self.assertEqual(keys({"automation":{},"some private route:123":{}}),["<redacted-key>","automation"])

    def test_depth_budget(self):
        data={}
        for i in range(18): data={"nested":data}
        with self.assertRaises(RuntimeError): locate(data,{"cycle":"irrelevant"})
