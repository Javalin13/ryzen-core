"""Offline tests for exclusive publisher-instruction ownership."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "diagnostics"))
try:
    from mission_context_integration import (
        AGENT_PUBLISHED, RUNNER_PUBLISHED, publisher_instruction,
    )
finally:
    sys.path.pop(0)


class PublicationOwnershipTests(unittest.TestCase):
    cycle = "mission-" + "a" * 32
    base = "b" * 40
    blob = "c" * 40

    def instruction(self, **kw):
        with patch("subprocess.check_output", side_effect=[self.base, self.blob]):
            return publisher_instruction(self.cycle, self.base, "/unused", **kw)

    def test_existing_agent_mode_is_unchanged(self):
        default = self.instruction()
        self.assertEqual(default, self.instruction(publication_mode=AGENT_PUBLISHED))
        self.assertIn("bridge_sync.py", default)
        self.assertIn("--base " + self.base, default)
        self.assertIn("--blob " + self.blob, default)
        self.assertIn("--id " + self.cycle, default)

    def test_runner_mode_has_no_separate_publication_command(self):
        instruction = self.instruction(publication_mode=RUNNER_PUBLISHED)
        self.assertIn("Do not invoke the publisher separately", instruction)
        self.assertIn("independently verifies", instruction)
        self.assertIn("preserve artifacts", instruction)
        self.assertNotIn("bridge_sync.py", instruction)
        self.assertNotIn("printf", instruction)

    def test_invalid_mode_refused(self):
        for mode in ("unknown", None, True, ""):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.instruction(publication_mode=mode)

    def test_runner_mode_still_requires_pinned_context(self):
        with patch("subprocess.check_output", return_value="d" * 40):
            with self.assertRaisesRegex(ValueError, "checkout"):
                publisher_instruction(self.cycle, self.base, "/unused",
                                      publication_mode=RUNNER_PUBLISHED)
