import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "diagnostics")
sys.path.insert(0, "07-runtime-scaffolding/apps/arc-factory/diagnostics/r05-operational-writer-gate")
from diagnostics import r05_native_route_preflight as probe


class NativeRoutePreflightTests(unittest.TestCase):
    def test_exact_native_signature(self):
        self.assertTrue(probe.route_signature(
            b"async def admit_route_wake(runner, adapter, source, text, producer, metadata=None, *, request_id=None, replay=None): pass"))
        self.assertFalse(probe.route_signature(
            b"async def admit_route_wake(runner, adapter): pass"))
        self.assertFalse(probe.route_signature(
            b"def admit_route_wake(runner, adapter, source, text, producer, metadata=None, *, request_id=None, replay=None): pass"))

    def test_missing_files_are_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = probe.inspect(Path(tmp), Path(tmp))
        self.assertEqual(set(result.values()), {"UNAVAILABLE"})

    def test_wrong_bytes_are_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "dispatch_freshness.py").write_text("different")
            result = probe.inspect(p, p)
        self.assertTrue(result["dispatcher"].startswith("MISMATCH "))

import unittest
from unittest import mock

from operational_writer_gate import qualify_systemd_executor, check_systemd_executor_gate, SystemdExCandidate


class OperationalWriterGateTests(unittest.TestCase):
    """Regression tests for R05 operational writer gate — systemd-executor qualification."""

    def test_authorized_systemd_ex_all_criteria(self):
        """systemd-executor with all 4 criteria met is authorized."""
        self.assertTrue(
            qualify_systemd_executor(SystemdExCandidate(
                pid=10986,
                exe_path="/usr/lib/systemd/systemd-executor",
                cgroup="/user.slice/user-1001.slice/user@1001.service/init.scope",
                expected_uid=1001,
                parent_comm="systemd",
            ))
        )

    def test_wrong_cgroup_rejected(self):
        """systemd-executor with wrong cgroup is rejected."""
        self.assertFalse(
            qualify_systemd_executor(SystemdExCandidate(
                pid=10986,
                exe_path="/usr/lib/systemd/systemd-executor",
                cgroup="/system.slice/user-1001.service/user@1001.service/init.scope",
                expected_uid=1001,
                parent_comm="systemd",
            ))
        )

    def test_wrong_uid_rejected(self):
        """systemd-executor with wrong UID is rejected."""
        self.assertFalse(
            qualify_systemd_executor(SystemdExCandidate(
                pid=10986,
                exe_path="/usr/lib/systemd/systemd-executor",
                cgroup="/user.slice/user-1001.slice/user@1001.service/init.scope",
                expected_uid=1000,
                parent_comm="systemd",
            ))
        )

    def test_wrong_parent_rejected(self):
        """systemd-executor with wrong parent is rejected (using override)."""
        self.assertFalse(
            qualify_systemd_executor(SystemdExCandidate(
                pid=10986,
                exe_path="/usr/lib/systemd/systemd-executor",
                cgroup="/user.slice/user-1001.slice/user@1001.service/init.scope",
                expected_uid=1001,
                parent_comm="init",
            ), override_parent_comm="init")
        )

    def test_wrong_path_rejected(self):
        """non-systemd-executor path is rejected."""
        self.assertFalse(
            qualify_systemd_executor(SystemdExCandidate(
                pid=10986,
                exe_path="/usr/bin/something_else",
                cgroup="/user.slice/user-1001.slice/user@1001.service/init.scope",
                expected_uid=1001,
                parent_comm="systemd",
            ))
        )

    def test_convenience_wrapper_authorized(self):
        """check_systemd_executor_gate authorizes qualified systemd-executor."""
        self.assertTrue(
            check_systemd_executor_gate(
                pid=10986,
                exe_path="/usr/lib/systemd/systemd-executor",
                cgroup="/user.slice/user-1001.slice/user@1001.service/init.scope",
                expected_uid=1001,
                parent_comm="systemd",
            )
        )

    def test_convenience_wrapper_wrong_parent(self):
        """check_systemd_executor_gate rejects systemd-executor with wrong parent."""
        self.assertFalse(
            check_systemd_executor_gate(
                pid=10986,
                exe_path="/usr/lib/systemd/systemd-executor",
                cgroup="/user.slice/user-1001.slice/user@1001.service/init.scope",
                expected_uid=1001,
                parent_comm="init",
            )
        )

    def test_unreadable_proc_fail_closed(self):
        """qualify_systemd_executor returns False when PID is None (fail-closed)."""
        self.assertFalse(
            qualify_systemd_executor(SystemdExCandidate(
                pid=None,
                exe_path="/usr/lib/systemd/systemd-executor",
                cgroup="/user.slice/user-1001.slice/user@1001.service/init.scope",
                expected_uid=1001,
                parent_comm="systemd",
            ))
        )
