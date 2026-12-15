"""Actual native drain adapter and bounded reversible VPS qualification.

No service stop/start, source replacement, policy creation, DB or model calls.
Run root-reviewed code as PRIME for marker mutations; never import PRIME-owned
code into root. The marker is exclusive, exact-owned and time-bounded. This
tests native admission drain telemetry, not a hard writer fence.
"""
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import hashlib
import json
import os
from pathlib import Path
import pwd
import signal
import stat
import subprocess
import sys
import time
import uuid

HOME=Path('/home/prime/.hermes')
MARKER=HOME/'.drain_request.json'
STATUS=HOME/'gateway_state.json'
# Execute as PRIME. Hard-link a fully written temporary file into the absent
# marker location; never replace someone else's marker. Removal checks bytes.
MARKER_HELPER=r'''
import os,sys,stat,tempfile,hashlib
from pathlib import Path
path=Path('/home/prime/.hermes/.drain_request.json')
def sync_parent():
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
action=sys.argv[1]
if action=='create':
    raw=sys.stdin.buffer.read(4097)
    if not raw or len(raw)>4096:raise RuntimeError('invalid marker')
    fd,tmp=tempfile.mkstemp(prefix='.r05-drain-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.link(tmp,path,follow_symlinks=False)
        sync_parent()
    finally:os.unlink(tmp)
elif action=='remove':
    want=sys.argv[2]
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        info=os.fstat(f.fileno())
        raw=f.read(4097)
    current=path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
        or len(raw)>4096 or hashlib.sha256(raw).hexdigest()!=want
        or (info.st_dev,info.st_ino)!=(current.st_dev,current.st_ino)):
        raise RuntimeError('marker ownership changed')
    path.unlink()
    sync_parent()
else:raise RuntimeError('unknown marker action')
'''


def require(ok,why):
    if not ok:raise RuntimeError(why)


def marker_bytes(now,epoch,token):
    require(bool(epoch),'native instantiation epoch unavailable')
    return json.dumps({'action':'drain','requested_at':now.isoformat(),
                       'principal':'ryz3n-r05-drain-'+token,'epoch':epoch,
                       'suppress_notification':True},
                      sort_keys=True,separators=(',',':')).encode()


def epoch():
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    ticks=Path('/proc/1/stat').read_text().rsplit(')',1)[1].split()[19]
    require(bool(boot and ticks),'boot epoch unavailable')
    return boot+':'+ticks


def as_prime(action,raw=None,digest=None):
    cmd=['/usr/sbin/runuser','-u','prime','--','/usr/bin/python3',
         '-I','-B','-c',MARKER_HELPER,action]
    if digest is not None:cmd.append(digest)
    subprocess.run(cmd,input=raw,check=True,timeout=20,
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def read_marker():
    fd=os.open(MARKER,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==pwd.getpwnam('prime').pw_uid,
                'unexpected marker owner/type')
        raw=f.read(4097)
        require(len(raw)<=4096,'oversized marker')
        return raw


class NativeDrain:
    def __init__(self,status,identity,*,clock=time.monotonic,sleep=time.sleep):
        self.status=status
        self.identity=identity
        self.clock=clock
        self.sleep=sleep
        self.raw=None

    def begin(self):
        require(not os.path.lexists(MARKER),'existing drain marker; do not overwrite')
        self.raw=marker_bytes(datetime.now(timezone.utc),epoch(),uuid.uuid4().hex)
        # Keep exact identity even if the subprocess times out after creation.
        print('DRAIN MARKER SHA256',hashlib.sha256(self.raw).hexdigest(),flush=True)
        as_prime('create',raw=self.raw)
        require(read_marker()==self.raw,'drain marker readback differs')

    def wait(self,state,timeout=90,*,idle=False,owned=False,after=None,samples=2):
        deadline=self.clock()+timeout
        last=None
        while self.clock()<deadline:
            require(self.identity(),'service/peer identity changed')
            if owned:require(self.raw is not None and read_marker()==self.raw,'drain ownership lost')
            else:require(not os.path.lexists(MARKER),'unexpected drain marker')
            data,stamp=self.status()
            if (data['state']==state and data['telegram_connected']
                    and (not idle or data['active_work_count']==0)
                    and (after is None or stamp>after)):
                if samples==1 or (last is not None and stamp>last):return True
                if last is None or stamp>last:last=stamp
            else:last=None
            self.sleep(1)
        return False

    def clear(self):
        if self.raw is None:return
        if not os.path.lexists(MARKER):
            self.raw=None
            return
        require(read_marker()==self.raw,'foreign drain marker; preserve')
        as_prime('remove',digest=hashlib.sha256(self.raw).hexdigest())
        require(not os.path.lexists(MARKER),'drain marker still present')
        self.raw=None


def rehearse(drain):
    """Actual marker enter/leave. A failed drain never proceeds to stop."""
    before,stamp=drain.status()
    require(before['state']=='running' and before['telegram_connected']
            and before['active_work_count']==0,'PRIME must be healthy and idle before rehearsal')
    try:
        drain.begin()
        require(drain.wait('draining',idle=True,owned=True,after=stamp),
                'fresh idle native drain not confirmed')
        drained,stamp=drain.status()
        require(drained['state']=='draining' and drained['active_work_count']==0
                and drained['telegram_connected'],'drain state changed before release')
        print('PASS: native draining state, zero aggregate work, Telegram connected',flush=True)
    finally:
        drain.clear()
    require(drain.wait('running',after=stamp,samples=1),'native serving state not restored')
    print('PASS: native serving state restored, same service and peer identities',flush=True)
    print('DRAIN REHEARSAL ONLY: no stop, restart, source replacement or dispatch',flush=True)


def main(expected,journal):
    require(os.geteuid()==0,'root required for reviewed orchestration')
    import importlib.util
    here=Path(__file__).resolve().parent
    for p in (here,*here.parents):
        st=p.lstat()
        require(st.st_uid==0 and not st.st_mode&0o022,'untrusted review path')
    def load(name,file):
        spec=importlib.util.spec_from_file_location(name,here/file)
        mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod
        spec.loader.exec_module(mod);return mod
    # Retain exact journal/source/status validation before any live marker.
    inspection=load('r05_inspection','inspect_maintenance.py')
    inspection.main(expected,journal)
    prep=load('r05_prep','prepare_production_journal.py')
    baseline=prep.service_snapshot()
    pid=int(baseline[0]['MainPID']);ticks=inspection.start_time(pid)
    def identity():
        with redirect_stdout(StringIO()):
            return prep.service_snapshot()==baseline and inspection.start_time(pid)==ticks
    def status():
        record=json.loads(inspection.read_regular(STATUS,1_000_000))
        data=inspection.runtime_health(record,pid,ticks,HOME,datetime.now(timezone.utc))
        stamp=datetime.fromisoformat(record['updated_at'].replace('Z','+00:00'))
        return data,stamp
    # SIGINT/SIGTERM unwind the marker ownership scope; SIGKILL/power loss
    # cannot be caught. Native marker expiry still bounds that orphan.
    def interrupted(*args):raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM,interrupted)
    signal.signal(signal.SIGINT,interrupted)
    rehearse(NativeDrain(status,identity))
    inspection.main(expected,journal)


if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('usage: rehearse_native_drain.py EXACT_COMMIT PROTECTED_JOURNAL')
    try:main(sys.argv[1],sys.argv[2])
    except (Exception,KeyboardInterrupt) as exc:
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
