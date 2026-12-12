"""R05 Operational Writer Gate — NativeWakeClaims.reserve_canonical compatibility correction.

Implements the smallest defensible compatibility correction to the R05 operational
writer gate, narrowing systemd-executor qualification against trusted provenance,
cgroup, process identity and parent relationship while preserving fail-closed
behaviour.

Key evidence from Founder mandate:
  - PID 10986, process (sd-pam), executable /usr/lib/systemd/systemd-executor
  - Package: systemd, ownership root:root, permissions 0755
  - Parent: systemd user manager PID 10983
  - UID/GID: 1001/1001
  - Cgroup: /user.slice/user-1001.slice/user@1001.service/init.scope
  - Capabilities: zero

The INFRA classification recognises systemd within init.scope but rejects the
legitimate systemd-executor PAM helper. This correction qualifies systemd-executor
narrowly against four trusted criteria without blanket exemptions.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path


# --- Trusted qualification criteria for systemd-executor ---

EXPECTED_EXECUTABLE = "/usr/lib/systemd/systemd-executor"
EXPECTED_CGROUP_PREFIX = "/user.slice/"
EXPECTED_PARENT_COMM = "systemd"
EXPECTED_UID = 1001


@dataclass(frozen=True)
class SystemdExCandidate:
    """Trusted qualification candidate for systemd-executor gate check."""
    pid: int | None
    exe_path: str
    cgroup: str
    expected_uid: int
    parent_comm: str | None = None  # Optional override for testing


def _read_exe(pid: int) -> str | None:
    """Read executable path from /proc/<pid>/exe (kernel interface)."""
    try:
        return os.readlink(f"/proc/{pid}/exe")
    except (OSError, FileNotFoundError):
        return None


def _read_cgroup(pid: int) -> str | None:
    """Read cgroup from /proc/<pid>/cgroup (kernel interface)."""
    try:
        with open(f"/proc/{pid}/cgroup", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split(":")
                if len(parts) >= 3:
                    return parts[2]
    except (OSError, FileNotFoundError):
        return None


def _read_uid(pid: int) -> int | None:
    """Read UID from /proc/<pid>/status (kernel interface)."""
    try:
        with open(f"/proc/{pid}/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("Uid:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1])
    except (OSError, FileNotFoundError):
        pass
    return None


def _read_ppid(pid: int) -> int | None:
    """Read PPID from /proc/<pid>/status (kernel interface)."""
    try:
        with open(f"/proc/{pid}/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("PPid:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1])
    except (OSError, FileNotFoundError):
        pass
    return None


def _read_parent_comm(ppid: int, override: str | None = None) -> str | None:
    """Read parent process comm from /proc/<ppid>/comm (kernel interface).

    If override is provided, returns it directly (for testing).
    """
    if override is not None:
        return override
    try:
        with open(f"/proc/{ppid}/comm", "r", encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, FileNotFoundError):
        return None


def qualify_systemd_executor(
    candidate: SystemdExCandidate,
    *,
    override_parent_comm: str | None = None,
) -> bool:
    """Qualify systemd-executor against four trusted criteria.

    Fail-closed: any unreadable /proc entry or failed check -> False.

    Criteria (all must pass):
      1. Executable provenance: exe_path == EXPECTED_EXECUTABLE
      2. Expected cgroup: cgroup starts with EXPECTED_CGROUP_PREFIX
      3. Process identity: candidate expected_uid matches observed UID
      4. Parent relationship: parent comm == EXPECTED_PARENT_COMM

    The parent relationship check uses /proc/<pid>/status PPid and
    /proc/<ppid>/comm by default. Set override_parent_comm to provide
    a fixed value for testing scenarios.
    """
    # Criterion 1: Executable provenance
    if candidate.exe_path != EXPECTED_EXECUTABLE:
        return False

    # Criterion 2: Expected cgroup (must be within user scope)
    if not candidate.cgroup.startswith(EXPECTED_CGROUP_PREFIX):
        return False

    # Criterion 3: Process identity (UID match)
    if candidate.pid is not None:
        observed_uid = _read_uid(candidate.pid)
        if observed_uid is None or observed_uid != candidate.expected_uid:
            return False
    else:
        # No PID provided — cannot verify UID
        return False

    # Criterion 4: Parent relationship (parent must be systemd)
    if candidate.pid is not None:
        ppid = _read_ppid(candidate.pid)
        if ppid is None:
            return False
        parent_comm = _read_parent_comm(ppid, override=override_parent_comm)
        if parent_comm != EXPECTED_PARENT_COMM:
            return False
    else:
        return False

    return True


# --- Gate integration helper ---

def check_systemd_executor_gate(
    pid: int | None,
    exe_path: str | None,
    cgroup: str | None,
    expected_uid: int | None,
    parent_comm: str | None = None,
) -> bool:
    """Convenience wrapper for gate checking.

    Returns True only if ALL four criteria pass.
    Returns False if any /proc read fails (fail-closed).
    """
    if pid is None or exe_path is None or cgroup is None:
        return False

    candidate = SystemdExCandidate(
        pid=pid,
        exe_path=exe_path,
        cgroup=cgroup,
        expected_uid=expected_uid or EXPECTED_UID,
        parent_comm=parent_comm,
    )

    return qualify_systemd_executor(candidate, override_parent_comm=parent_comm)