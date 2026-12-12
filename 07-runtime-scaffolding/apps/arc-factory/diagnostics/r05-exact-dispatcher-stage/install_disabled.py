"""Founder-operated, disabled-only R05 installation from the protected journal.

No automatic/manual wake policy, claims DB, new permissions, provider calls or
peer service controls. Explicit --apply is required. Operational exclusion is
cooperative: the Founder must not run concurrent updates, cron work, other
maintenance or PRIME sessions. Unknown writers/activators fail closed.
"""
from contextlib import redirect_stdout
from datetime import datetime,timezone
import fcntl
import hashlib
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import uuid

HERE=Path(__file__).resolve().parent
FACTS_SHA='48df0c94fd30b7275baf565565ad8fdf68171efbe932477eacd822c41905836b'
GENERATION='35dacd25591449c2885299383baed187'
INSTALL_KEY='a98afbf556c9f9a8'
HOME=Path('/home/prime/.hermes')
FACTS=HOME/'installs'/INSTALL_KEY/'facts.json'

def require(ok,why):
    if not ok:raise RuntimeError(why)

def load(name,file):
    spec=importlib.util.spec_from_file_location(name,HERE/file)
    mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod
    spec.loader.exec_module(mod);return mod

DIRECT_PROBE=r'''
import hashlib,importlib,json,pathlib,sys
root,control,prefix,cache,state=map(str,sys.argv[1:6])
rows=json.loads(sys.argv[6])
assert pathlib.Path(sys.prefix).resolve()==pathlib.Path(prefix)
sys.pycache_prefix=cache
sys.path[:0]=[control,root,*sys.argv[7:]]
for name,path,want in rows:
    p=pathlib.Path(path)
    assert hashlib.sha256(p.read_bytes()).hexdigest()==want,name
    mod=importlib.import_module(name)
    assert pathlib.Path(mod.__file__).resolve()==p,name
if state=='new':
    for name,symbol in (('dispatch_freshness','stage_pinned'),
        ('autobridge_manual_host','manual_consume'),('autobridge_auto_host','schedule_tick'),
        ('gateway.session_authority','_ryz3n_manual_fence'),
        ('gateway.session_automation','_ryz3n_auto_write_gate')):
        assert callable(getattr(sys.modules[name],symbol)),name
print('R05_INSTALLED_IMPORT_OK',state,len(rows))
'''

def dependency_guard(q,inspection):
    require(hashlib.sha256(inspection.read_regular(FACTS,4_000_000)).hexdigest()==FACTS_SHA,
            'committed PM facts changed; requalification required')
    for name,want in q.DEPENDENCIES.items():
        p=q.CTRL/name
        info=p.lstat()
        require(info.st_uid==0 and not info.st_mode&0o022 and
                inspection.git_blob(inspection.read_regular(p,5_000_000))==want,
                'installed control dependency changed: '+name)
    for name,want in inspection.NATIVE.items():
        require(inspection.git_blob(inspection.read_regular(q.GW/name,5_000_000))==want,
                'native maintenance source changed: '+name)
    return True

def installed_imports(q,tx,journal,selection,prime,state):
    require(state in ('old','new'),'invalid import state')
    require(all(s==state for _,s in tx.inspect(journal)),'installed state differs before import')
    candidates,roots=selection
    python=candidates[0]
    prefix=python.parent.parent.resolve()
    rows=[]
    for row,target,old,new in tx._load(journal):
        raw=old if state=='old' else new
        if raw is None:continue
        group,name=row['name'].split('/')
        module=('gateway.' if group=='gateway' else '')+name.removesuffix('.py')
        rows.append((module,str(target),hashlib.sha256(raw).hexdigest()))
    base=Path(tempfile.mkdtemp(prefix='ryz3n-r05-installed-import-',dir='/run'))
    base.chmod(0o755)
    home=base/'home';home.mkdir(mode=0o700);os.chown(home,prime.pw_uid,prime.pw_gid)
    try:
        out=q.service_probe(python,base,home,DIRECT_PROBE,
            [q.GW.parent,q.CTRL,prefix,home/'pycache',state,json.dumps(rows),*roots])
        require(out.splitlines()[-1:]==[f'R05_INSTALLED_IMPORT_OK {state} {len(rows)}'],
                'direct installed import evidence absent')
        require(all(s==state for _,s in tx.inspect(journal)),'installed state changed during import')
        print(out.splitlines()[-1],flush=True)
        return True
    finally:
        shutil.rmtree(base)

class GuardedTransaction:
    def __init__(self,tx,guard):
        self.tx=tx;self.guard=guard
    def inspect(self,journal):return self.tx.inspect(journal)
    def apply(self,journal):return self.tx.apply(journal,guard=self.guard)
    def rollback(self,journal):return self.tx.rollback(journal,guard=self.guard)

def main(expected,journal,mode):
    require(os.geteuid()==0,'root required')
    require(mode in ('--check','--apply'),'explicit mode required')
    prep=load('r05_prep','prepare_production_journal.py')
    for p in (HERE,*HERE.glob('*.py')):prep.trusted_path(p)
    inspection=load('r05_inspection','inspect_maintenance.py')
    rehearsal=load('r05_rehearsal','rehearse_host_transaction.py')
    q=load('r05_qualify','qualify_runtime_boundary.py')
    restart=load('r05_restart','rehearse_prime_restart.py')
    native=load('r05_native','rehearse_native_drain.py')
    writer=load('r05_writer','operational_writer_gate.py')
    adapter=load('r05_adapter','production_host_adapter.py')
    maintenance=load('r05_maintenance','production_maintenance.py')
    tx=rehearsal.tx
    journal=Path(journal)
    inspection.main(expected,str(journal))
    lock=os.open(journal.parent/'maintenance.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(not list(journal.parent.glob('production-install-*.jsonl')),
                'prior production install record exists; reconcile instead of replay')
        logs=list(journal.parent.glob('restart-rehearsal-*.jsonl'))
        require(bool(logs),'original restart qualification record absent')
        for log in logs:
            lines=log.read_text().splitlines()
            require(bool(lines) and json.loads(lines[-1])['state']=='original_restarted_healthy',
                    'unresolved original restart record')
        prime=prep.pwd.getpwnam('prime')
        baseline=prep.service_snapshot()
        service=restart.PrimeService(prep,baseline,inspection)
        peers=q.peer_gate(prep)
        selection=q.interpreter(service.original_pid)
        expected_python=HOME/'installs'/INSTALL_KEY/'environments'/GENERATION/'venv/bin/python'
        require(selection[0][0]==expected_python,'qualified PM interpreter changed')
        dependency_guard(q,inspection)
        directory=prep.gateway_directory(q.GW,prime)
        def disabled():return restart.policies_disabled(q.CTRL,HOME)
        def peer_gate():
            with redirect_stdout(StringIO()):
                return q.peer_gate(prep)==peers
        def writer_gate(phase):
            prep.prime_private_group(prime)
            prep.trusted_path(q.CTRL)
            require(prep.gateway_directory(q.GW,prime)==directory,'gateway directory changed')
            require(disabled(),'wake authorization unexpectedly present')
            dependency_guard(q,inspection)
            tx.inspect(journal)
            require(peer_gate(),'peer boundary changed')
            counts=writer.inventory(service,peers,phase)
            if phase=='stopped':
                require(host.drain.raw is not None and native.read_marker()==host.drain.raw,
                        'owned drain lost while stopped')
                body=json.loads(host.drain.raw)
                stamp=datetime.fromisoformat(body['requested_at'])
                age=(datetime.now(timezone.utc)-stamp).total_seconds()
                require(body['epoch']==native.epoch() and -5<=age<1800,'maintenance drain no longer fresh')
            if phase=='preflight':print('OPERATIONAL WRITER INVENTORY',json.dumps(counts,sort_keys=True),flush=True)
            return True
        def journal_check(path):
            inspection.journal_gate(tx,rehearsal,prep,path,prime)
        def make_drain(pid,ticks):
            return native.NativeDrain(lambda:service.status(pid,ticks),
                    lambda:service.identity(pid,ticks))
        def probe(state):
            dependency_guard(q,inspection)
            return installed_imports(q,tx,journal,selection,prime,state)
        log=journal.parent/('production-install-'+uuid.uuid4().hex+'.jsonl')
        def record(state):restart.durable_record(log,state)
        host=adapter.ProductionHost(service=service,make_drain=make_drain,record=record,
                journal_check=journal_check,writer_gate=writer_gate,peer_gate=peer_gate,
                disabled=disabled,import_probe=probe)
        host.preflight(journal)
        require(not os.path.lexists(native.MARKER),'unexpected drain marker')
        print('PASS: operational preflight; all originals intact, no unreviewed PRIME writer observed',flush=True)
        if mode=='--check':
            print('CHECK ONLY: no service stop or source replacement',flush=True)
            return
        print('PRODUCTION MAINTENANCE RECORD',log,flush=True)
        def interrupted(*args):raise RuntimeError('operator interruption')
        signal.signal(signal.SIGINT,interrupted);signal.signal(signal.SIGTERM,interrupted)
        result=maintenance.install(GuardedTransaction(tx,host.exclusive_stopped),journal,host)
        print('MAINTENANCE RESULT',result.state,result.reason,flush=True)
        require(result.state=='installed_disabled','installation did not reach disabled serving state')
        try:
            require(all(s=='new' for _,s in tx.inspect(journal)),'postflight candidate drift')
            require(disabled() and not os.path.lexists(native.MARKER),'postflight wake/drain state differs')
            require(peer_gate(),'postflight peer boundary changed')
            require(q.interpreter(host.pid)[0][0]==expected_python,'postflight PM generation changed')
            dependency_guard(q,inspection)
        except Exception:
            record('postflight_review_required')
            raise
        record('installed_disabled_postflight')
        print('PASS: 11 exact production files installed, native serving healthy, peers unchanged',flush=True)
        print('AUTO/MANUAL WAKE DISABLED: no activation, DB or dispatch',flush=True)
    finally:
        os.close(lock)

if __name__=='__main__':
    if len(sys.argv)!=4:raise SystemExit('usage: install_disabled.py EXACT_COMMIT JOURNAL --check|--apply')
    try:main(sys.argv[1],sys.argv[2],sys.argv[3])
    except Exception as exc:
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
