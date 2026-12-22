"""Historical-expectation compatibility calibration with synthetic records."""
import json
import sqlite3
import unittest
from calibrate_admission_fingerprint import historical_expectation
from lux_admission_examiner import verify_admission
import test_lux_admission_examiner as fixtures
CYCLE,TARGET,ROUTE,AID=fixtures.CYCLE,fixtures.TARGET,fixtures.ROUTE,fixtures.AID
from lux_native_examiner import EvidenceRefused

class HistoricalFingerprintCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.AdmissionProofTests()
        self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.db=self.fixture.db

    def snapshot(self):
        self.db.commit();self.db.execute("PRAGMA query_only=ON");self.db.execute("BEGIN")

    def test_calibration_hashes_match_but_marks_no_authority(self):
        self.fixture.insert();self.snapshot()
        review,summary=historical_expectation(self.db,CYCLE)
        self.assertTrue(summary["historical_fingerprint_matches"])
        self.assertTrue(summary["principal_matches_native_route"])
        self.assertFalse(summary["production_authorized"])
        self.assertEqual(verify_admission(self.db,review).target_session_id,TARGET)
        safe=json.dumps(summary)
        self.assertNotIn(TARGET,safe);self.assertNotIn(ROUTE,safe);self.assertNotIn(AID,safe)

    def test_wrong_fingerprint_blocks_calibration(self):
        self.fixture.insert(payload_digest="0"*64);self.snapshot()
        with self.assertRaises(EvidenceRefused):historical_expectation(self.db,CYCLE)

    def test_historical_ambiguous_request_refuses(self):
        self.fixture.insert();self.fixture.insert(seq=2)
        self.snapshot()
        with self.assertRaises(EvidenceRefused):historical_expectation(self.db,CYCLE)
