"""Operational writer inventory for R05 maintenance.

This is a cooperative maintenance gate, not a sandbox against malicious PRIME
or another root operator. Only known infrastructure and the qualified peer
cgroup may remain while the gateway is stopped. Unknown processes or automatic
user activators block installation; no process is killed or permission changed.
Process identity is maintenance evidence only, never automatic mission credit.
Automatic wake remains prohibited; this module does not activate it.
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
    """Recognize only PRIME's systemd PAM helper during cooperative maintenance."""
    try:
        if exe != TRUSTED_EXE or not trusted_exe(exe):
            return False
        child = _process_identity(pid)
        child_exe, group, uid, parent_pid, role = child
        if (child_exe != exe or group != EXPECTED_CGROUP or uid != UID
                or role != '(sd-pam)' or parent_pid <= 0 or parent_pid == pid):
            return False
        parent = _process_identity(parent_pid)
        parent_exe, parent_group, parent_uid, _, parent_role = parent
        if (parent_exe != TRUSTED_MANAGER or parent_group != EXPECTED_CGROUP
                or parent_uid != UID or parent_role != 'systemd'
                or not trusted_exe(parent_exe)):
            return False
        manager = subprocess.check_output(
            ['systemctl', 'show', 'user@1001.service', '-p', 'MainPID', '--value'],
            text=True, timeout=20).strip()
        return (int(manager) == parent_pid and _process_identity(pid) == child
                and _process_identity(parent_pid) == parent)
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
            ticks=int((proc/'stat').read_text().rsplit(')',1)[1].split()[19])
            result.append((int(proc.name),groups[0],exe,ticks))
        except (FileNotFoundError,ProcessLookupError):
            if proc.exists():raise RuntimeError('potential writer changed during inspection')
    return tuple(sorted(result))

def active_units(command):
    raw=subprocess.check_output(command+['list-units','--all','--plain','--no-legend','--no-pager',
        '--type=service,socket,timer,path'],text=True,timeout=20)
    units=[]
    for line in raw.splitlines():
        fields=line.split()
        if not fields:continue
        require(len(fields)>=4,'malformed user unit inventory')
        name,load,active,sub=fields[:4]
        if active in ('inactive','failed'):continue
        require(active=='active','user unit transition: '+name)
        if name.endswith('.service'):
            require(name in ALLOWED_UNITS,'unreviewed active user service: '+name)
        elif name.endswith('.socket'):
            require(name in ALLOWED_SOCKETS,'unreviewed user socket: '+name)
        else:
            raise RuntimeError('active user automatic trigger: '+name)
        units.append(name)
    return tuple(sorted(units))

def inventory(service,peer_snapshot,phase):
    require(phase in ('preflight','before_stop','stopped'),'invalid maintenance phase')
    peers=tuple(row[2] for row in peer_snapshot)
    units=active_units(service.command)
    if phase=='stopped':
        require(service.stopped(),'PRIME not cleanly stopped')
        require('hermes-gateway.service' not in units,'gateway unit still active')
    else:
        require('hermes-gateway.service' in units,'gateway not active')
    before=relevant_processes()
    counts={}
    for pid,group,exe,ticks in before:
        kind=classify((pid,group,exe),service.group,peers,phase)
        counts[kind]=counts.get(kind,0)+1
    require(relevant_processes()==before,'potential writer set changed during inspection')
    require(active_units(service.command)==units,'active user units changed during inspection')
    if phase!='stopped':require(counts.get('gateway',0)>0,'gateway process not observed')
    return counts
