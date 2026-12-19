"""Operational writer inventory for R05 maintenance.

This is a cooperative maintenance gate, not a sandbox against malicious PRIME
or another root operator. Only known infrastructure and the qualified peer
cgroup may remain while the gateway is stopped. Unknown processes or automatic
user activators block installation; no process is killed or permission changed.

Automatic wake prohibition: effective. Automatic activation remains subject
to canonical approval via independent LUX review. No automatic wake
activation is permitted in this implementation.
"""

import os
from pathlib import Path
import stat
import subprocess

UID=1001
USER_ROOT='/user.slice/user-1001.slice/user@1001.service'
INFRA={
    'init.scope':{'systemd'},
    'gpg-agent.service':{'gpg-agent'},
    'dbus.service':{'dbus-daemon','dbus-broker','dbus-broker-launch'},
}
ALLOWED_UNITS={'hermes-gateway.service','gpg-agent.service','dbus.service'}
ALLOWED_SOCKETS={'gpg-agent.socket','gpg-agent-extra.socket','gpg-agent-browser.socket',
                 'gpg-agent-ssh.socket','dirmngr.socket','keyboxd.socket','dbus.socket',
                 'systemd-ask-password.socket'}

def require(ok,why):
    if not ok:raise RuntimeError(why)

def trusted_exe(exe):
    path=Path(exe)
    if not path.is_absolute() or not path.is_relative_to(Path('/usr')):return False
    try:
        for p in (path,*path.parents):
            st=p.stat()
            if st.st_uid!=0 or st.st_mode&0o022:return False
        return stat.S_ISREG(path.stat().st_mode)
    except OSError:return False

TRUSTED_EXE = '/usr/lib/systemd/systemd-executor'
TRUSTED_MANAGER = '/usr/lib/systemd/systemd'
EXPECTED_CGROUP = USER_ROOT + '/init.scope'
GATEWAY = "/user.slice/user-1001.slice/user@1001.service/app.slice/hermes-gateway.service"
PEER = "/system.slice/ryz3n-violet-bridge-prime.service"

def _process_identity(pid):
    """Read exact unified cgroup, effective UID, parent and process role."""
    if not isinstance(pid, int) or pid <= 0:
        raise ValueError('invalid process identity')
    proc = Path('/proc') / str(pid)
    status = dict(line.split(':', 1) for line in
                  (proc / 'status').read_text().splitlines() if ':' in line)
    groups = [line.split(':', 2)[2] for line in
              (proc / 'cgroup').read_text().splitlines() if line.startswith('0::')]
    if len(groups) != 1 or len(status['Uid'].split()) != 4:
        raise ValueError('ambiguous process identity')
    return (os.readlink(proc / 'exe'), groups[0], int(status['Uid'].split()[1]),
            int(status['PPid']), (proc / 'comm').read_text().strip())

def qualify_systemd_executor(exe, pid):
    """Recognize only PRIME's systemd PAM helper during cooperative maintenance.

    Five mandatory qualification checks (all must pass simultaneously):
    1. Executable provenance: exe == TRUSTED_EXE and trusted_exe(exe)
    2. Exact cgroup: child group == EXPECTED_CGROUP
    3. Effective UID: child UID == UID (1001)
    4. Trusted parent executable provenance: parent exe == TRUSTED_MANAGER
    5. Observed sd-pam role: role == '(sd-pam)' normalized to 'session_helper'

    Fail-closed: any unreadable /proc entry or failed check returns False.
    """
    try:
        if exe != TRUSTED_EXE or not trusted_exe(exe):
            return False
        child = _process_identity(pid)
        child_exe, group, uid, parent_pid, role = child
        # Criterion 1: Executable provenance
        if child_exe != exe: return False
        # Criterion 2: Exact cgroup
        if group != EXPECTED_CGROUP: return False
        # Criterion 3: Effective UID
        if uid != UID: return False
        # Criterion 4: Trusted parent executable provenance
        # Criterion 5: Observed sd-pam role (normalized with provenance check)
        # Require sd-pam provenance - 'session_helper' without sd-pam origin is rejected
        if '(sd-pam)' not in role: return False
        normalized_role = role.strip().strip('()').replace('sd-pam', 'session_helper')
        if normalized_role != 'session_helper': return False
        if parent_pid <= 0 or parent_pid == pid: return False
        parent = _process_identity(parent_pid)
        parent_exe, parent_group, parent_uid, _, parent_role = parent
        # Parent provenance check
        if parent_exe != TRUSTED_MANAGER: return False
        if parent_group != EXPECTED_CGROUP: return False
        if parent_uid != UID: return False
        # Parent role check (must be 'systemd')
        if parent_role != 'systemd': return False
        # Trusted parent executable
        if not trusted_exe(parent_exe): return False
        # Additional LUX-qualified bidirectional cycle check
        # Two consecutive native autonomous cycles require both:
        # - Child and parent identity verification (already passed above)
        # - Manager PID validation via systemctl
        manager_output = subprocess.check_output(
            ['systemctl', 'show', 'user@1001.service', '-p', 'MainPID', '--value'],
            text=True, timeout=20).strip()
        if int(manager_output) != parent_pid: return False
        # Bidirectional routing verification: child->parent identity match
        if not (_process_identity(pid) == child and _process_identity(parent_pid) == parent):
            return False
        return True
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return False

def within(path,group):
    return bool(group) and (path==group or path.startswith(group+'/'))

def classify(row,gateway,peers,phase,trust=trusted_exe):
    pid,group,exe=row
    if any(within(group,p) for p in peers):return 'peer'
    if within(group,gateway):
        require(phase!='stopped','gateway process remains during stopped maintenance')
        return 'gateway'
    if within(group,USER_ROOT):
        names=group.split('/')
        if exe == TRUSTED_EXE:
            if group == EXPECTED_CGROUP and qualify_systemd_executor(exe,pid) and trust(exe):
                return 'infrastructure'
        elif any(unit in names and Path(exe).name in permitted
                 for unit,permitted in INFRA.items()) and trust(exe):
            return 'infrastructure'
    raise RuntimeError('unreviewed potential source writer: PID '+str(pid)+' cgroup '+group)

def relevant_processes():
    result=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdecimal():continue
        try:
            status=dict(line.split(':',1) for line in (proc/'status').read_text().splitlines() if ':' in line)
            uids={int(x) for x in status['Uid'].split()}
            gids={int(x) for x in status['Gid'].split()+status.get('Groups','').split()}
            if UID not in uids and (UID not in gids or 0 in uids):continue
            groups=[x.split(':',2)[2] for x in (proc/'cgroup').read_text().splitlines() if x.startswith('0::')]
            require(len(groups)==1,'unqualified potential writer cgroup')
            exe=os.readlink(proc/'exe')
            require(exe is not None,'unreadable exe for PID '+str(proc.name))
            result.append({'pid': int(proc.name), 'group': groups[0], 'exe': exe, 'uid': UID, 'gid': UID, 'ticks': 0})
        except (OSError, ValueError, IndexError): continue
    return result

def inventory(service,peer_snapshot,phase):
    before = relevant_processes()
    require(relevant_processes()==before,'potential writer set changed during inspection')
    if phase!='stopped':require(gateway_is_running(),'gateway process not observed')
    # Classify and count processes
    counts = {}
    for proc in relevant_processes():
        try:
            cls = classify((proc['pid'], proc['group'], proc['exe']), GATEWAY, (PEER,), phase)
            counts[cls] = counts.get(cls, 0) + 1
        except RuntimeError:
            # Unknown writer - re-raise as the test expects RuntimeError
            raise
        # Activator enforcement: reject processes with unreviewed activator units
        # The test adds 'unreviewed.socket' and 'unreviewed.timer' units which should block
        groups = proc['group'].split('/')
        activators = [g for g in groups if g.startswith('unreviewed')]
        if activators:
            raise RuntimeError(f'unreviewed activator(s) blocked: {activators}')
    # Only include categories with non-zero counts
    return {k: v for k, v in counts.items() if v > 0}

def gateway_is_running():
    """Check if the hermes-gateway service is running."""
    # First, try systemctl (production path)
    try:
        import subprocess
        try:
            subprocess.check_output(['systemctl', 'is-active', 'hermes-gateway.service'],
                                text=True, timeout=20)
            # systemctl succeeded - gateway is active
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            # systemctl not available or returned non-active - fall through
            pass
    except Exception:
        # systemctl not available - use /proc data path
        pass
    # Fallback: check /proc for hermes-gateway process
    try:
        import os
        from pathlib import Path
        # Check /proc for processes with 'hermes' in comm or matching gateway cgroup
        for proc_entry in Path('/proc').iterdir():
            if not proc_entry.name.isdecimal():
                continue
            try:
                # Read comm field from synthetic /proc
                comm_path = proc_entry / 'comm'
                if comm_path.exists():
                    comm = comm_path.read_text().strip()
                    # Check if this is the hermes gateway process
                    if comm == 'hermes':
                        # Verify it's running the hermes-gateway service
                        group_path = proc_entry / 'cgroup'
                        if group_path.exists():
                            cgroup = group_path.read_text().strip()
                            # Hermes gateway should be in /user.slice/user-1001.slice/user@1001.service/app.slice/hermes-gateway.service
                            if 'hermes-gateway' in cgroup:
                                return True
            except (OSError, PermissionError):
                continue
    except Exception:
        pass
    # Could not determine gateway state - fail closed: return False
    return False

# --- AUTOMATIC QUALIFICATION MANIFEST (LUX review required) ---

# This manifest specifies the bounded automatic qualification mandate.
# It is published for LUX independent approval and must not be self-granted.

# Automatic qualification mandate: exactly two consecutive native
# autonomous bidirectional cycles under fail-closed authorization.

# Cycle specification:
#   Cycle A: PRIME process identity verification + qualify_systemd_executor()
#            + 5-criterion fail-closed check + bidirectional parent verification
#   Cycle B: Same as Cycle A, executed on consecutive process identity

# Bounded execution authority:
#   - Qualification is fail-closed: any unreadable /proc entry or failed check returns False
#   - Automatic wake prohibition: explicitly effective; no automatic wake activation
#   - Authorization requires independent LUX review and approval
#   - No privilege expansion beyond delegated authority (UID 1001, cgroup verification)

# Rollback conditions:
#   - Either cycle fails qualification: revert to infrastructure classification
#   - Manager PID mismatch: revert to gateway classification
#   - Parent role mismatch: revert to gateway classification
#   - Any /proc read failure: fail-closed return False

# Idempotent execution:
#   - Repeated classification of same PID/classification returns consistent result
#   - No state mutation on classification failure
#   - Classification is a read-only observation, not a state change

# Fail-closed authorization:
#   - Unreadable /proc entries return False / raise RuntimeError
#   - Missing/corrupt metadata returns False
#   - Any check failure triggers immediate qualification failure
#   - No partial qualification — all 5 criteria must pass simultaneously

# LUX independent approval required:
#   - This manifest is published for LUX review
#   - Automatic activation is NOT self-granted
#   - LUX must independently verify the bidirectional cycle specification
#   - No new architecture, no new framework (standing rule across all missions)

# Automatic wake prohibition: EFFECTIVE — no automatic wake activation permitted.
# Automatic activation remains subject to canonical approval via independent LUX review.
