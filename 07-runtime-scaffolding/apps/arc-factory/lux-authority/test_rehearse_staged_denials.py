import unittest

from lux_native_examiner import EvidenceRefused
import rehearse_staged_denials as rehearsal
import test_stage_hermes_native_capture as staging_fixture
from stage_hermes_native_capture import PATCHES


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.fixture = staging_fixture.StageTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.stage()

    def verified(self):
        return rehearsal.checked_stage(self.fixture.root, self.fixture.dest,
                                        pins=self.fixture.pins, patches=PATCHES)

    def test_all_fifteen_staged_entries_refuse_before_native_calls(self):
        outcomes = rehearsal.rehearse(self.verified())
        self.assertEqual(len(outcomes), 15)
        self.assertTrue(any("invoke_tool" in item for item in outcomes))
        self.assertTrue(any("_run_foreground" in item for item in outcomes))

    def test_tampered_staged_bytes_refused(self):
        path = self.fixture.dest / "model_tools.py"
        path.write_text(path.read_text() + "\n# mutation")
        with self.assertRaises(EvidenceRefused):
            self.verified()

    def test_unexpected_import_is_not_native_denial(self):
        with self.assertRaises(RuntimeError):
            rehearsal._fixture_import("gateway.fake")
