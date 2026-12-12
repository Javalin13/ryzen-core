"""Read-only final host gate inspection for the prepared R05 journal.

No service action, imports from live PRIME code, marker/policy creation, or
writes to the journal. Native source identities are from the pinned Hermes
upstream revision reviewed by LUX. Process evidence is not a security boundary
or proof that all peer dependencies have been reviewed.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys

HERE=Path(__file__).resolve().parent
BASE=Path('/var/lib/ryz3n-r05-maintenance')
NATIVE={
    'drain_control.py':'e005b94867986382089efef07030b41c91e3e2ce',
    'run_shutdown.py':'2d8de14b24a24fd256a5e3f4271f5e90f33d3bb9',
    'status.py':'417e9665b5abd55ab7a1645de0216324595a7f12',
    'run.py':'2413780daa392f936ccab7a3a8b1d491d00aaa5f',
    'run_startup.py':'8332027900e622a1ff2a9f1684b5eda36d7b66ad',
    'run_runtime.py':'9bdef2cb6d4ce24ce10eaea36dfa1a6ca9325dd0',
}


def require(ok,why):
    if not ok:raise RuntimeError(why)


def read_regular(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode),'not regular: '+path.name)
        data=f.read(limit+1)
        require(len(data)<=limit,'oversized input: '+path.name)
        return data


def git_blob(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()


def start_time(pid):
    return int((Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()[19])


def runtime_health(record,pid,ticks,home,now):
    """Native status is telemetry, not a drain request or independent proof of work."""
    require(isinstance(record,dict),'invalid native status')
    require(type(record.get('pid')) is int and record['pid']==pid
            and type(record.get('start_time')) is int and record['start_time']==ticks,
            'stale or different native process identity')
    require(record.get('hermes_home')==str(home),'native status home differs')
    stamp=datetime.fromisoformat(record['updated_at'].replace('Z','+00:00'))
    require(stamp.tzinfo is not None,'native status timestamp lacks timezone')
    age=(now-stamp).total_seconds()
    require(-5<=age<=120,'native status heartbeat stale')
    state=record.get('gateway_state')
    require(state in ('running','draining','degraded'),'native gateway not serving')
    count=record.get('active_agents')
    require(type(count) is int and count>=0,'native work count unavailable')
    platforms=record.get('platforms')
    require(isinstance(platforms,dict),'native platform status unavailable')
    telegram=platforms.get('telegram')
    require(isinstance(telegram,dict),'native Telegram status unavailable')
    return {'state':state,'active_work_count':count,'telegram_connected':telegram.get('state')=='connected'}


def journal_gate(tx,rehearsal,prep,journal,prime):
    prep.trusted_path(BASE)
    prep.trusted_path(journal)
    require(journal.parent.parent==BASE and journal.name=='journal'
            and journal.parent.name.startswith('prepared-'),'unexpected journal location')
    roots={'control':rehearsal.CONTROL,'gateway':rehearsal.GATEWAY}
    rows=tx._load(journal)
    require(len(rows)==len(rehearsal.MANIFEST),'journal target count differs')
    for (row,target,old,new),(group,name,old_id,new_sha) in zip(rows,rehearsal.MANIFEST):
        require(row['name']==group+'/'+name and target==roots[group]/name,'journal target differs')
        require((old_id is None and old is None) or tx.matches(old,old_id),'journal original differs')
        require(tx.matches(new,'sha256:'+new_sha),'journal candidate differs')
        if old is None:
            require(row['old_meta'] is None and row['new_meta']=={'uid':0,'gid':0,'mode':0o644},
                    'new control metadata differs')
        else:
            prep.validate_metadata(group,name,row['old_meta'],prime)
            require(row['new_meta']==row['old_meta'],'replacement metadata differs')
            require(not os.listxattr(target,follow_symlinks=False),'extended metadata drift')
    require(all(s=='old' for _,s in tx.inspect(journal)),'live target drift; no install')


def peer_entrypoint(pid,source_root):
    """Report only existing Python script paths/hash and coarse source-tree references.

    Never dump process argv/env, tokens, file contents or status private payload.
    Absence of direct references is not proof of transitive import isolation.
    """
    base=Path('/proc')/str(pid)
    args=(base/'cmdline').read_bytes().split(b'\0')
    cwd=Path(os.readlink(base/'cwd'))
    safe=[]
    for arg in args[1:]:
        try:value=arg.decode('utf-8')
        except UnicodeError:continue
        if not re.fullmatch(r'[A-Za-z0-9_./+-]{1,512}\.py',value):continue
        p=Path(value)
        p=(p if p.is_absolute() else cwd/p).resolve()
        if not p.is_file():continue
        # A regular Python entry script is useful evidence; do not print arbitrary arguments.
        if not any(p.is_relative_to(r) for r in (Path('/opt'),Path('/var/lib/violet'),Path('/home/prime'))):continue
        raw=read_regular(p,2_000_000)
        safe.append((str(p),hashlib.sha256(raw).hexdigest(),p.is_relative_to(source_root),
                     str(source_root).encode() in raw))
    env=(base/'environ').read_bytes().split(b'\0')
    pythonpath=next((x.split(b'=',1)[1] for x in env if x.startswith(b'PYTHONPATH=')),None)
    overlap=False
    for part in (pythonpath.split(b':') if pythonpath is not None else ()):
        try:
            p=Path(os.fsdecode(part)) if part else cwd
            p=(p if p.is_absolute() else cwd/p).resolve()
            overlap=overlap or p.is_relative_to(source_root) or source_root.is_relative_to(p)
        except (OSError,ValueError):
            overlap=True
    return safe,overlap


def main(expected,journal):
    require(os.geteuid()==0,'root required for protected journal inspection')
    # The caller runs the entire checkout under /root at an exact reviewed commit.
    for p in (HERE,*HERE.parents):
        st=p.lstat()
        require(st.st_uid==0 and not st.st_mode&0o022,'untrusted review directory')
    require(re.fullmatch(r'[0-9a-f]{40}',expected) is not None,'exact checkout required')
    git=['/usr/bin/git','-C',str(HERE)]
    require(subprocess.check_output(git+['rev-parse','HEAD'],text=True).strip()==expected,'review checkout differs')
    require(not subprocess.check_output(git+['status','--porcelain'],text=True).strip(),'dirty review checkout')
    # Import only root-reviewed source, never installed user-writable gateway code.
    import importlib.util
    def load(name,file):
        spec=importlib.util.spec_from_file_location(name,HERE/file)
        module=importlib.util.module_from_spec(spec);sys.modules[name]=module
        spec.loader.exec_module(module);return module
    prep=load('r05_prep','prepare_production_journal.py')
    rehearsal=load('r05_rehearsal','rehearse_host_transaction.py')
    tx=rehearsal.tx
    prime=pwd.getpwnam('prime')
    home=Path(prime.pw_dir)/'.hermes'
    ctrl=rehearsal.CONTROL;gw=rehearsal.GATEWAY
    prep.trusted_path(ctrl);prep.prime_private_group(prime);prep.gateway_directory(gw,prime)
    for path in (ctrl/'autowake-canary.json',ctrl/'manual_consume.blob',
                 home/'ryz3n-autobridge',home/'.drain_request.json'):
        require(not os.path.lexists(path),'existing state/authorization: '+path.name)
    journal_gate(tx,rehearsal,prep,Path(journal),prime)
    print('JOURNAL MATCH: 11 targets, all original; wake policies and drain marker absent',flush=True)
    for name,want in NATIVE.items():
        actual=git_blob(read_regular(gw/name,5_000_000))
        require(actual==want,'native maintenance source differs: '+name+' '+actual)
        print('NATIVE MATCH',name,actual,flush=True)
    before=prep.service_snapshot()
    service=before[0];pid=int(service['MainPID']);ticks=start_time(pid)
    status=runtime_health(json.loads(read_regular(home/'gateway_state.json',1_000_000)),
                          pid,ticks,home,datetime.now(timezone.utc))
    print('PRIME STATUS',json.dumps(status,sort_keys=True),flush=True)
    source_root=gw.parent
    for unit,ppid,*_ in before[3]:
        scripts,overlap=peer_entrypoint(int(ppid),source_root)
        print('PEER ENTRY',unit,'pythonpath_overlap',overlap,'scripts',json.dumps(scripts),flush=True)
    require(prep.service_snapshot()==before and start_time(pid)==ticks,'service topology changed during inspection')
    print('READ-ONLY PASS: journal, native maintenance source and status identity inspected',flush=True)
    print('REVIEW REQUIRED: peer dependency/writer isolation; actual drain and restart not yet exercised',flush=True)


if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('usage: inspect_maintenance.py EXACT_COMMIT PROTECTED_JOURNAL')
    try:main(sys.argv[1],sys.argv[2])
    except Exception as exc:
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
