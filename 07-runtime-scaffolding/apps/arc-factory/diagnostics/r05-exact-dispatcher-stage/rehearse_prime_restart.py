"""Exact PRIME user-service stop/start adapter; original-source rehearsal only.

Uses the already-qualified native drain and protected journal. Never changes
source, policy, claims DB, unit configuration or peer services. The maintenance
record is durable, but a crash still requires operator reconciliation. Service
is intentionally interrupted for this rehearsal; ordinary auto-wake stays off.
"""
from contextlib import redirect_stdout
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

HERE=Path(__file__).resolve().parent

def require(ok,why):
    if not ok:raise RuntimeError(why)

def load(name,file):
    spec=importlib.util.spec_from_file_location(name,HERE/file)
    mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod
    spec.loader.exec_module(mod);return mod

def durable_record(path,state,detail=''):
    raw=(json.dumps({'at':datetime.now(timezone.utc).isoformat(),'state':state,
                     'detail':detail},sort_keys=True)+'\n').encode()
    fd=os.open(path,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'ab') as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def cgroup_empty(path):
    if not path.startswith('/') or '..' in Path(path).parts or path=='/':
        return False
    root=Path('/sys/fs/cgroup')
    require((root/'cgroup.controllers').is_file(),'cgroup v2 required')
    cg=root/path.lstrip('/')
    if not cg.exists():return True
    events=dict(line.split() for line in (cg/'cgroup.events').read_text().splitlines())
    return events.get('populated')=='0'

class PrimeService:
    FIELDS=('Id','LoadState','ActiveState','SubState','MainPID','ControlGroup',
            'KillMode','Result','ExecMainCode','ExecMainStatus')
    def __init__(self,prep,baseline,inspection):
        self.prep=prep;self.baseline=baseline;self.inspection=inspection
        self.uid=prep.pwd.getpwnam('prime').pw_uid
        self.command=['/usr/sbin/runuser','-u','prime','--','/usr/bin/env',
            'XDG_RUNTIME_DIR=/run/user/'+str(self.uid),
            'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/'+str(self.uid)+'/bus',
            '/usr/bin/systemctl','--user']
        self.original_pid=int(baseline[0]['MainPID'])
        self.original_ticks=inspection.start_time(self.original_pid)
        self.group=baseline[0]['ControlGroup']

    def show(self):
        return self.prep.show(self.command,self.prep.UNIT,self.FIELDS)

    def running_snapshot(self):
        with redirect_stdout(StringIO()):
            data=self.prep.service_snapshot()
        require(data[3]==self.baseline[3],'peer service identity changed')
        original=self.baseline[0];current=data[0]
        for field in ('Id','LoadState','ControlGroup','KillMode','FragmentPath','WorkingDirectory'):
            require(current[field]==original[field],'PRIME unit configuration changed')
        require(data[1:3]==self.baseline[1:3],'PRIME executable or cwd changed')
        return data

    def identity(self,pid,ticks):
        data=self.running_snapshot()
        return int(data[0]['MainPID'])==pid and self.inspection.start_time(pid)==ticks

    def stopped(self):
        s=self.show()
        return (s['Id']==self.prep.UNIT and s['LoadState']=='loaded'
                and s['ActiveState']=='inactive' and s['SubState']=='dead'
                and s['MainPID']=='0' and s['Result']=='success'
                and cgroup_empty(self.group))

    def stop(self):
        # No kill, restart or action on the user manager or peer units.
        subprocess.run(self.command+['stop',self.prep.UNIT],check=True,timeout=240)
        require(self.stopped(),'clean inactive/empty-cgroup state not established')

    def start(self):
        require(self.stopped(),'refuse start from uncertain service state')
        subprocess.run(self.command+['start',self.prep.UNIT],check=True,timeout=180)

    def status(self,pid,ticks):
        record=json.loads(self.inspection.read_regular(
            Path('/home/prime/.hermes/gateway_state.json'),1_000_000))
        data=self.inspection.runtime_health(record,pid,ticks,
            Path('/home/prime/.hermes'),datetime.now(timezone.utc))
        stamp=datetime.fromisoformat(record['updated_at'].replace('Z','+00:00'))
        return data,stamp

    def await_native_status(self,pid,ticks,timeout=120):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            require(self.identity(pid,ticks),'new service or peer identity changed')
            try:
                self.status(pid,ticks)
                return
            except (OSError,ValueError,KeyError,RuntimeError):
                time.sleep(1)
        raise RuntimeError('fresh native startup status unavailable')

    def await_new_identity(self,timeout=120):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            data=self.show()
            if data['ActiveState']=='active' and data['SubState']=='running':
                snap=self.running_snapshot()
                pid=int(snap[0]['MainPID']);ticks=self.inspection.start_time(pid)
                require((pid,ticks)!=(self.original_pid,self.original_ticks),
                        'original process identity unexpectedly reused')
                return pid,ticks
            if data['ActiveState']=='failed':raise RuntimeError('PRIME start failed')
            time.sleep(1)
        raise RuntimeError('new PRIME process not ready')

def policies_disabled(ctrl,home):
    return not any(os.path.lexists(p) for p in (ctrl/'autowake-canary.json',
                    ctrl/'manual_consume.blob',home/'ryz3n-autobridge'))

def restart_original(service,drain,record,assert_original,make_new_drain):
    """No file mutation. Never restart blindly after an uncertain stop."""
    assert_original()
    status,stamp=drain.status()
    require(status['state']=='running' and status['telegram_connected']
            and status['active_work_count']==0,'healthy idle PRIME required')
    record('begin')
    try:
        drain.begin()
        record('drain_owned',hashlib.sha256(drain.raw).hexdigest())
        require(drain.wait('draining',idle=True,owned=True,after=stamp),'drain not confirmed')
        assert_original()
        require(drain.identity(),'PRIME or peer identity changed')
        record('stop_requested')
        service.stop()
        record('stopped')
        assert_original()
        record('start_requested')
        service.start()
        pid,ticks=service.await_new_identity()
        service.await_native_status(pid,ticks)
        new=make_new_drain(pid,ticks)
        new.raw=drain.raw
        require(new.wait('draining',idle=True,owned=True,after=stamp),'new process drained health unconfirmed')
        assert_original()
        record('new_process_drained')
        _,drained_stamp=new.status()
        drain.clear()
        new.raw=None
        require(new.wait('running',after=drained_stamp,samples=1),'new serving health unconfirmed')
        assert_original()
        record('original_restarted_healthy')
        print('PASS: original PRIME clean stop, empty cgroup, new process, native serving health',flush=True)
        return True
    except (Exception,KeyboardInterrupt) as exc:
        # Original files were never replaced. Recover only a definitely stopped
        # service; don't stop a possibly healthy or busy new instance.
        record('recovery_requested',type(exc).__name__)
        try:
            assert_original()
            if service.stopped():
                service.start()
                record('recovery_start_requested')
        finally:
            drain.clear()
        record('operator_health_review_required')
        raise
    finally:
        drain.clear()

def main(expected,journal):
    require(os.geteuid()==0,'root required')
    prep=load('r05_prep','prepare_production_journal.py')
    for p in (HERE,HERE/'prepare_production_journal.py',HERE/'inspect_maintenance.py',
              HERE/'rehearse_native_drain.py',HERE/'rehearse_host_transaction.py',HERE/'deployment_transaction.py'):
        prep.trusted_path(p)
    inspection=load('r05_inspection','inspect_maintenance.py')
    native=load('r05_drain','rehearse_native_drain.py')
    rehearsal=load('r05_rehearsal','rehearse_host_transaction.py')
    journal=Path(journal)
    inspection.main(expected,str(journal))
    # Prevent concurrent R05 maintenance executors; not a lock against other
    # PRIME processes or unrelated systemd operators.
    lock=os.open(journal.parent/'maintenance.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for previous in journal.parent.glob('restart-rehearsal-*.jsonl'):
            lines=previous.read_text().splitlines()
            require(bool(lines) and json.loads(lines[-1])['state']=='original_restarted_healthy',
                    'previous restart rehearsal needs operator reconciliation')
        baseline=prep.service_snapshot()
        service=PrimeService(prep,baseline,inspection)
        prime=prep.pwd.getpwnam('prime')
        ctrl=rehearsal.CONTROL;home=Path(prime.pw_dir)/'.hermes'
        def assert_original():
            require(policies_disabled(ctrl,home),'wake policy or claims state present')
            inspection.journal_gate(rehearsal.tx,rehearsal,prep,journal,prime)
        def new_drain(pid,ticks):
            return native.NativeDrain(lambda:service.status(pid,ticks),
                lambda:service.identity(pid,ticks))
        drain=new_drain(service.original_pid,service.original_ticks)
        log=journal.parent/('restart-rehearsal-'+uuid.uuid4().hex+'.jsonl')
        print('MAINTENANCE RECORD',log,flush=True)
        def record(state,detail=''):durable_record(log,state,detail)
        def interrupted(*args):raise KeyboardInterrupt()
        signal.signal(signal.SIGINT,interrupted);signal.signal(signal.SIGTERM,interrupted)
        restart_original(service,drain,record,assert_original,new_drain)
        try:inspection.main(expected,str(journal))
        except Exception:
            record('postflight_review_required')
            raise
        print('RESTART REHEARSAL ONLY: originals unchanged; no policy, DB, installation or dispatch',flush=True)
    finally:
        os.close(lock)

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('usage: rehearse_prime_restart.py EXACT_COMMIT PROTECTED_JOURNAL')
    try:main(sys.argv[1],sys.argv[2])
    except (Exception,KeyboardInterrupt) as exc:
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
