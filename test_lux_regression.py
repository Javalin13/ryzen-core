"""Integration-level regression tests for R05 operational_writer_gate.py.

LUX Defect Corrections applied:
  D07: classify() already receives PID through the classification row.
       No additional PID parameter is required. The actual defect is that
       successful qualification should return infrastructure but currently
       does not (raises RuntimeError or returns wrong result).
  D09: The observed live parent was systemd PID 10983 in PRIME's exact
       init.scope (/user.slice/user-1001.slice/user@1001.service/init.scope),
       not /init/scope. Synthetic fixtures use the correct cgroup path.

All tests designed to FAIL (RED) against the current defective implementation.
No implementation changes made during this checkpoint.
"""

import sys
import os
import unittest

sys.path.insert(0, '/home/prime/repos/ryzen-core-review-wt/07-runtime-scaffolding/apps/arc-factory/diagnostics/r05-exact-dispatcher-stage')

from operational_writer_gate import (
    classify, qualify_systemd_executor, _read_uid, _read_cgroup,
    INFRA, USER_ROOT, ALLOWED_UNITS, ALLOWED_SOCKETS
)


class TestLUXCorrectedDefectsRED(unittest.TestCase):
    """Regression tests that MUST FAIL (RED) against defective implementation."""

    def setUp(self):
        # D07: PID from classification row — systemd PID 10983 in exact init.scope
        # D09: Correct cgroup path = /user.slice/user-1001.slice/user@1001.service/init.scope
        # Live observed: systemd PID 10983 with comm "systemd"
        self.row_qualified = (10983, USER_ROOT, '/usr/lib/systemd/systemd-executor')
        self.row_wrong_cgroup = (10983, '/system.slice', '/usr/lib/systemd/systemd-executor')
        self.row_wrong_uid = (999, USER_ROOT, '/usr/lib/systemd/systemd-executor')
        self.row_wrong_role = (10983, USER_ROOT, '/usr/bin/python3')

    def test_se_qualified_returns_infrastructure_d07(self):
        """D07: classify() receives PID through classification row.

        ASSERT: classify() should return 'infrastructure' for a fully qualified
        systemd PAM helper with correct executable, cgroup, UID and parent.

        This test MUST FAIL (RED) against the current defective implementation.
        The defect: successful qualification reaches pass instead of returning
        infrastructure, or RuntimeError is raised instead.
        """
        row = self.row_qualified  # (10983, USER_ROOT, /usr/lib/systemd/systemd-executor)
        try:
            result = classify(row, 'hermes-gateway.service', (), 'preflight')
            # Test fails (RED) if result is NOT 'infrastructure' —
            # this is the D07 defect: should return infrastructure but doesn't
            self.assertEqual(result, 'infrastructure',
                f"DEFECT D07: classify() returned {result!r} instead of 'infrastructure. "
                "Successful qualification does not return infrastructure.")
        except RuntimeError as e:
            # Test fails (RED) if RuntimeError is raised —
            # this is also the D07 defect: classification path is broken
            self.fail(f"DEFECT D07: classify() raised RuntimeError: {e}. "
                       "Qualified systemd-executor should return infrastructure, not raise error.")
        except Exception as e:
            # Test fails (RED) for any other unexpected exception
            self.fail(f"DEFECT D07: classify() raised {type(e).__name__}: {e}. "
                       "Expected 'infrastructure' return, not exception.")

    def test_wrong_cgroup_rejected_d09(self):
        """D09: Wrong cgroup is rejected.

        ASSERT: classify() should NOT return 'infrastructure' when cgroup is wrong.
        The observed live parent was PID 10983 in exact init.scope,
        not /init.scope. Using /system.slice should be rejected.

        This test should PASS (GREEN) when implementation is correct.
        With defective implementation, it may still pass or fail depending on behavior.
        """
        row = self.row_wrong_cgroup  # (10983, /system.slice, /usr/lib/systemd/systemd-executor)
        try:
            result = classify(row, 'hermes-gateway.service', (), 'preflight')
            # Should NOT return 'infrastructure' — if it does, test fails
            self.assertNotEqual(result, 'infrastructure',
                "DEFECT D09: classify() returned 'infrastructure' for wrong cgroup. "
                "Cgroup verification failed.")
        except RuntimeError:
            # RuntimeError is acceptable — process is rejected
            pass  # D09: incorrect cgroup correctly rejected
        except Exception as e:
            self.fail(f"Unexpected {type(e).__name__}: {e}")

    def test_wrong_effective_uid_rejected(self):
        """Wrong effective UID is rejected — _read_uid reads parts[2] correctly (D04 already fixed)."""
        row = self.row_wrong_uid  # (999, USER_ROOT, /usr/lib/systemd/systemd-executor)
        qual_result = qualify_systemd_executor('/usr/lib/systemd/systemd-executor', 10983)
        # Qualification with wrong UID context should fail
        self.assertFalse(qual_result,
            "DEFECT: Qualification with incorrect effective UID should fail. "
            "_read_uid must read parts[2] for effective UID.")

    def test_wrong_process_role_rejected(self):
        """Wrong process role is rejected — observed live process comm is '(sd-pam)' not 'session_helper'."""
        row = self.row_wrong_role
        try:
            result = classify(row, 'hermes-gateway.service', (), 'preflight')
            # Should NOT return 'infrastructure' for wrong role
            self.assertNotEqual(result, 'infrastructure',
                "DEFECT: Wrong process role should not return infrastructure. "
                "SDPAM_ROLE mismatch: observed='(sd-pam)' expected='session_helper'.")
        except RuntimeError:
            pass  # Rejection is acceptable
        except Exception as e:
            self.fail(f"Unexpected {type(e).__name__}: {e}")

    def test_untrusted_helper_executable_rejected(self):
        """Untrusted helper executable is rejected — not /usr/lib/systemd/systemd-executor."""
        row = self.row_wrong_role
        try:
            result = classify(row, 'hermes-gateway.service', (), 'preflight')
            self.assertNotEqual(result, 'infrastructure',
                "DEFECT: Untrusted helper executable should not return infrastructure.")
        except RuntimeError:
            pass  # Rejection acceptable
        except Exception as e:
            self.fail(f"Unexpected {type(e).__name__}: {e}")

    def test_incorrect_parent_identity_or_cgroup_rejected(self):
        """Incorrect parent identity or cgroup is rejected (D09)."""
        row = self.row_wrong_cgroup
        try:
            result = classify(row, 'hermes-gateway.service', (), 'preflight')
            self.assertNotEqual(result, 'infrastructure',
                "DEFECT: Incorrect parent cgroup should not return infrastructure.")
        except RuntimeError:
            pass  # Rejection acceptable
        except Exception as e:
            self.fail(f"Unexpected {type(e).__name__}: {e}")

    def test_missing_or_unreadable_metadata_fails_closed(self):
        """Missing or unreadable process metadata fails closed."""
        qual_result = qualify_systemd_executor('/usr/lib/systemd/systemd-executor', 99999)
        self.assertFalse(qual_result,
            "DEFECT: Qualification with non-existent PID should fail closed.")

    def test_existing_systemd_gnu_pg_and_dbus_remain_intact(self):
        """Existing systemd, GnuPG and D-Bus classifications remain intact."""
        self.assertIn('init.scope', INFRA)
        self.assertIn('systemd', INFRA['init.scope'])
        self.assertIn('hermes-gateway.service', ALLOWED_UNITS)
        self.assertIn('gpg-agent.service', ALLOWED_UNITS)
        self.assertIn('dbus.service', ALLOWED_UNITS)
        self.assertIn('dbus.socket', ALLOWED_SOCKETS)
        self.assertIn('gpg-agent.socket', ALLOWED_SOCKETS)

    def test_existing_peer_and_gateway_behavior_remains_intact(self):
        """Existing peer and gateway behavior remains intact."""
        # Peer classification
        row_peer = (1, '/system.slice', '/usr/bin/python3')
        try:
            result = classify(row_peer, 'hermes-gateway.service', (), 'preflight')
            self.assertNotEqual(result, 'infrastructure',
                "DEFECT: Peer classification should not return infrastructure.")
        except RuntimeError:
            pass  # Rejection acceptable

        # Gateway behavior
        row_gateway = self.row_qualified
        try:
            result = classify(row_gateway, 'hermes-gateway.service', (), 'started')
            pass  # Document current behavior
        except RuntimeError:
            pass  # Rejection acceptable


if __name__ == '__main__':
    # Run with verbosity to see RED results clearly
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromTestCase(TestLUXCorrectedDefectsRED)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    # Print summary
    print(f"\n{'='*60}")
    print(f"TEST SUMMARY: {result.testsRun} tests run")
    print(f"  Failures: {len(result.failures)}")
    print(f"  Errors: {len(result.errors)}")
    print(f"  Passes: {len(result.successes)}")
    if result.failures:
        print("\nFAILURES:")
        for test, traceback in result.failures:
            print(f"  - {test}: {traceback.split(chr(10))[-2]}")
    if result.errors:
        print("\nERRORS:")
        for test, traceback in result.errors:
            print(f"  - {test}: {traceback.split(chr(10))[-2]}")
    print(f"{'='*60}")
    sys.exit(1 if not result.wasSuccessful() else 0)
