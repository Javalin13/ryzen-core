"""V6.34 scratch candidate tests. Run with candidate directory first on sys.path."""
import sqlite3
import unittest
from unittest.mock import patch
from lux_native_examiner import EvidenceRefused
import lux_native_protected_runtime as runtime
import test_lux_native_capture_gate as capture_fixture
import test_lux_native_protected_runtime as baseline

_original_phase = capture_fixture.GateTest.phase_fixture

def _phase_with_epoch(self, phase, fields=None, **changes):
    native, record = _original_phase(self, phase, fields, **changes)
    native.rollback()
    native.execute("PRAGMA query_only=OFF")
    native.execute("CREATE TABLE runtime_epoch(singleton INTEGER PRIMARY KEY,epoch INTEGER)")
    native.execute("INSERT INTO runtime_epoch VALUES(1,?)", (record["owner_epoch"],))
    native.commit()
    native.execute("PRAGMA query_only=ON")
    native.execute("BEGIN")
    return native, record

class ClaimFenceTests(baseline.RuntimeTests):
    def setUp(self):
        p = patch.object(capture_fixture.GateTest, "phase_fixture", _phase_with_epoch)
        p.start()
        self.addCleanup(p.stop)
        super().setUp()

    def test_snapshot_mutations(self):
        with self.scope():
            runtime.rehearse_claim_fence_negatives()

    def test_entry_checks_new_epoch(self):
        with self.scope():
            with sqlite3.connect(self.native) as db:
                db.execute("UPDATE runtime_epoch SET epoch=epoch+1")
            with self.assertRaises(EvidenceRefused):
                self.entry()

    def test_registry_checks_settled_admission(self):
        with self.scope():
            self.entry()
            with sqlite3.connect(self.native) as db:
                db.execute("UPDATE session_admissions SET status='terminal',outcome='interrupted'")
            with self.assertRaises(EvidenceRefused):
                self.dispatch()
            self.assertEqual(self.calls, 0)
            with sqlite3.connect(self.capture) as cap:
                self.assertEqual(cap.execute("SELECT phase FROM native_capture").fetchone(), ("claimed",))

if __name__ == "__main__":
    unittest.main()
