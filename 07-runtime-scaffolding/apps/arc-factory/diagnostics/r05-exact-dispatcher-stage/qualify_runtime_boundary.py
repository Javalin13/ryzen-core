"""Runtime isolation and actual candidate import qualification; no installation.

The peer gate checks current effective filesystem views, not merely unit settings.
The import probe uses the actual PRIME interpreter, with candidate modules overlaid
in memory, no live source writes and a transient network-isolated systemd unit.
No gateway startup, provider requests, authorization or persistent policy changes.
"""
from contextlib import redirect_stdout
import hashlib
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
CTRL=Path('/opt/ryz3n-prime-control')
GW=Path('/home/prime/.hermes/hermes-agent/gateway')
PEERS=('hermes-violet-gateway.service','ryz3n-violet-bridge-prime.service')
DEPENDENCIES={
 'master_alignment_guard.py':'3d37d4e19680c35517ec7c45fc8d116b7a709915',
 'worklist_context.py':'2d481e20ff03da8325017fc02dc659cb6f913b33',
 'mission_context_integration.py':'fe11226d7baadefa3a338708e27c2649f4f2d027',
 'mission_context.py':'fedc1c51586e58fb8972bc6047b03e1bb1758868',
}
FIELDS=('Id','ActiveState','MainPID','ControlGroup','User','ProtectHome','ProtectSystem',
        'NoNewPrivileges','ReadWritePaths')
PROBE=r'''
import importlib, importlib.abc, importlib.util, pathlib, sys
root, control, native, expected_prefix = map(pathlib.Path,sys.argv[1:5])
for dependency in reversed(sys.argv[5:]):sys.path.insert(0,dependency)
assert pathlib.Path(sys.prefix).resolve()==expected_prefix, "interpreter prefix changed"
sys.path.insert(0,str(root))
sys.path.insert(0,str(control))
names={
 'gateway.run_inbound':native/'run_inbound.py',
 'gateway.session_authority':native/'session_authority.py',
 'gateway.session_automation':native/'session_automation.py',
 'gateway.run_goals':native/'run_goals.py',
}
class CandidateFinder(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname in names:
            return importlib.util.spec_from_file_location(fullname,names[fullname])
sys.meta_path.insert(0,CandidateFinder())
for name,path in names.items():
    module=importlib.import_module(name)
    assert pathlib.Path(module.__file__).resolve()==path, name
for name in ('dispatch_freshness','autobridge_native_ingress','autobridge_manual_host',
             'autobridge_auto_host','autobridge_hermes_route','autobridge_wake',
             'mission_publication_gate'):
    module=importlib.import_module(name)
    assert pathlib.Path(module.__file__).resolve()==control/(name+'.py'), name
assert callable(sys.modules['dispatch_freshness'].stage_pinned)
assert callable(sys.modules['autobridge_manual_host'].manual_consume)
assert callable(sys.modules['autobridge_auto_host'].schedule_tick)
assert callable(sys.modules['gateway.session_authority']._ryz3n_manual_fence)
assert callable(sys.modules['gateway.session_automation']._ryz3n_auto_write_gate)
print("R05_IMPORT_OK: 11 exact candidate module origins")
'''

def require(ok,why):
    if not ok:raise RuntimeError(why)

def load(name,file):
    spec=importlib.util.spec_from_file_location(name,HERE/file)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module
    spec.loader.exec_module(module);return module

def group_pids(group):
    require(group.startswith('/') and group!='/' and '..' not in Path(group).parts,'invalid peer cgroup')
    root=Path('/sys/fs/cgroup')/group.lstrip('/')
    require(root.is_dir(),'peer cgroup missing')
    return {int(line) for path in root.rglob('cgroup.procs') for line in path.read_text().splitlines()}

def process_fence(pid):
    proc=Path('/proc')/str(pid)
    status=dict(line.split(':',1) for line in (proc/'status').read_text().splitlines() if ':' in line)
    require(int(status['CapEff'].strip(),16)==0 and status['NoNewPrivs'].strip()=='1',
            'peer process privilege boundary differs')
    view=proc/'root'
    # ProtectHome must actually hide the target tree in the peer mount view.
    try:(view/GW.relative_to('/')).stat()
    except (FileNotFoundError,PermissionError):pass
    else:raise RuntimeError('PRIME gateway visible to peer process')
    require(os.statvfs(view/CTRL.relative_to('/')).f_flag & os.ST_RDONLY,
            'control directory not read-only in peer view')
    # Existing descriptors can survive mount restrictions. Refuse visible source handles.
    for fd in (proc/'fd').iterdir():
        try:target=os.readlink(fd)
        except FileNotFoundError:continue
        if target.startswith(str(GW.parent)+'/') or target.startswith(str(CTRL)+'/'):
            raise RuntimeError('peer holds PRIME source/control descriptor')

def peer_gate(prep):
    result=[]
    for unit in PEERS:
        d=prep.show(['/usr/bin/systemctl'],unit,FIELDS)
        require(d['Id']==unit and d['ActiveState']=='active','peer not active')
        require(d['ProtectHome']=='yes' and d['ProtectSystem']=='strict'
                and d['NoNewPrivileges']=='yes','peer sandbox settings differ')
        expected='/var/lib/violet /var/lib/violet/founder-conversation' if unit==PEERS[0] else ''
        require(set(d['ReadWritePaths'].split())==set(expected.split()),'peer writable paths differ')
        require(d['User']==('violet' if unit==PEERS[0] else 'prime'),'peer user differs')
        pids=group_pids(d['ControlGroup'])
        require(int(d['MainPID']) in pids,'peer main PID not in cgroup')
        for pid in sorted(pids):process_fence(pid)
        require(group_pids(d['ControlGroup'])==pids,'peer process set changed')
        result.append((unit,d['MainPID'],d['ControlGroup'],tuple(sorted(pids))))
        print('PEER EFFECTIVE FENCE',unit,'processes',len(pids),'PASS',flush=True)
    return tuple(result)

def interpreter_candidates(exe,argv,env):
    """Preserve virtualenv aliases; resolving them loses the Python prefix."""
    candidates=[]
    virtual=env.get('VIRTUAL_ENV')
    if virtual:candidates.append(Path(virtual)/'bin/python')
    if argv and argv[0].startswith('/'):candidates.append(Path(argv[0]))
    for folder in env.get('PATH','').split(':'):
        if folder.startswith('/'):
            candidates.extend((Path(folder)/'python',Path(folder)/'python3'))
    result=[]
    for candidate in candidates:
        try:
            if (candidate.is_absolute() and candidate.is_relative_to(Path('/home/prime'))
                    and '..' not in candidate.parts and candidate.is_file()
                    and os.path.samefile(candidate,exe) and candidate not in result):
                result.append(candidate)
        except OSError:continue
    return tuple(result)


def committed_dependency(root, home, exe, maps, handles):
    """Read PM's committed generation without executing PM or altering its state.

    Do not use an arbitrary cached venv. Require the exact committed install
    record, a matching Python binary, and live mapped-library or lease evidence.
    """
    import re
    key=hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:16]
    install=home/'installs'/key
    facts=install/'facts.json'
    if not facts.is_file():return None
    raw=facts.read_bytes()
    require(len(raw)<=4_000_000,'oversized PM dependency record')
    value=json.loads(raw.decode('utf-8-sig')).get('packages',{}).get('venv',{}).get('environment')
    if value is None:return None
    require(isinstance(value,str) and Path(value).is_absolute(),'invalid PM environment record')
    venv=Path(value).resolve()
    generations=(install/'environments').resolve()
    require(venv.is_relative_to(generations) and generations.is_relative_to(home.resolve()),
            'committed PM environment outside PRIME install')
    cfg=venv/'pyvenv.cfg'
    require(cfg.is_file(),'committed PM environment missing')
    version=re.search(r'(?m)^\s*(?:version|version_info)\s*=\s*(\d+)\.(\d+)',cfg.read_text())
    require(version is not None,'committed Python version unknown')
    site_root=venv/('lib/python'+'.'.join(version.groups()))/'site-packages'
    require(site_root.is_dir() and (site_root/'ruamel'/'yaml').is_dir(),
            'committed dependency tree does not contain ruamel.yaml')
    gen=venv.parent
    lease=install/'leases'/'environments'/gen.name
    mapped=any(line.split(maxsplit=5)[-1].startswith(str(venv)+'/') for line in maps.splitlines() if len(line.split(maxsplit=5))==6)
    leased=any(item.startswith(str(lease)+'/') or item.startswith(str(gen/'.leases')+'/') for item in handles)
    require(mapped or leased,'committed generation not evidenced in live process')
    python=venv/'bin/python'
    require(python.is_file(),'committed generation interpreter missing')
    require(os.path.samefile(python,exe) or hashlib.sha256(python.read_bytes()).digest()==hashlib.sha256(exe.read_bytes()).digest(),
            'committed interpreter binary differs from running PRIME')
    return python,site_root,hashlib.sha256(raw).hexdigest()


def interpreter(pid):
    proc=Path('/proc')/str(pid)
    exe=Path(os.readlink(proc/'exe'))
    argv=[os.fsdecode(x) for x in (proc/'cmdline').read_bytes().split(b'\0')]
    env={}
    # Read only dependency-selection variables. Never reproduce the process environment.
    for field in (proc/'environ').read_bytes().split(b'\0'):
        key,sep,value=field.partition(b'=')
        if sep and key in (b'VIRTUAL_ENV',b'PATH',b'PYTHONPATH',b'PYTHONUSERBASE',b'PYTHONHOME'):
            env[os.fsdecode(key)]=os.fsdecode(value)
    candidates=interpreter_candidates(exe,argv,env)
    require(bool(candidates),'actual Python invocation path not established')
    # Explicit, existing source roots from the live service; no arbitrary cwd,
    # user environment replay, implicit .pth processing, or new dependency install.
    roots=[]
    for field in env.get('PYTHONPATH','').split(':'):
        if not field:continue
        path=Path(field)
        require(path.is_absolute() and path.is_dir(),'unqualified live PYTHONPATH entry')
        resolved=path.resolve()
        require(any(resolved.is_relative_to(root) for root in
                    (Path('/home/prime'),Path('/usr/lib'),Path('/usr/local/lib'),Path('/opt'))),
                'unqualified dependency root')
        if resolved not in roots:roots.append(resolved)
    # PM activation changes sys.path after exec; /proc/environ need not reflect that.
    pm_source=GW.parent/'pm/environments.py'
    if pm_source.is_file():
        raw=pm_source.read_bytes()
        require(hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==
                '7e2de7b2f20aa2f6da9e0385e7ede03d4ce924fe','installed PM environment contract differs')
        handles=[]
        for fd in (proc/'fd').iterdir():
            try:handles.append(os.readlink(fd))
            except FileNotFoundError:continue
        committed=committed_dependency(GW.parent,Path('/home/prime/.hermes'),exe,
                                       (proc/'maps').read_text(),handles)
        if committed is not None:
            python,site_root,facts_sha=committed
            candidates=(python,)+tuple(c for c in candidates if c!=python)
            roots=[site_root,*[r for r in roots if r!=site_root]]
            print('PM COMMITTED GENERATION',site_root,'facts SHA256',facts_sha,flush=True)
    print('INTERPRETER CANDIDATES',len(candidates),'explicit dependency roots',len(roots),
          'custom userbase',bool(env.get('PYTHONUSERBASE')),'custom pythonhome',bool(env.get('PYTHONHOME')),flush=True)
    return candidates,tuple(roots)


def service_probe(python,base,home,code,args):
    # No inherited gateway credentials or model configuration. All host trees
    # read-only; only private test home writable. No network or provider calls.
    cmd=['/usr/bin/systemd-run','--quiet','--wait','--collect','--pipe','--uid=prime',
         '--property=ProtectSystem=strict','--property=ProtectHome=read-only',
         '--property=PrivateNetwork=yes','--property=NoNewPrivileges=yes',
         '--property=PrivateTmp=yes','--property=RuntimeMaxSec=120',
         '--property=ReadWritePaths='+str(home),'--working-directory='+str(home),
         '/usr/bin/env','-i','HOME='+str(home),'HERMES_HOME='+str(home),
         'PATH=/usr/bin:/bin','LANG=C.UTF-8','HERMES_INSTALL_STATE_DIR='+str(home/'pm-state'),str(python),'-I','-B','-c',code,*map(str,args)]
    r=subprocess.run(cmd,capture_output=True,text=True,timeout=150)
    if r.returncode!=0:
        # Never disclose arbitrary module error text (may contain configuration).
        import re
        detail=[line for line in r.stderr.splitlines() if line.startswith(('ModuleNotFoundError:','ImportError:','AssertionError:'))]
        missing=re.search(r"No module named '([A-Za-z0-9_.]+)'",detail[-1]) if detail else None
        print('IMPORT PROBE REFUSAL',detail[-1].split(':',1)[0] if detail else 'nonzero exit',
              missing.group(1) if missing else '',flush=True)
        raise RuntimeError('isolated interpreter/import probe failed')
    return r.stdout.strip()

def import_gate(tx,journal,selection,prime):
    # PrivateTmp hides host /tmp and /var/tmp inside the transient unit.
    base=Path(tempfile.mkdtemp(prefix='ryz3n-r05-import-',dir='/run'))
    base.chmod(0o755)
    home=base/'home';home.mkdir(mode=0o700);os.chown(home,prime.pw_uid,prime.pw_gid)
    control=base/'control';control.mkdir(mode=0o755)
    native=base/'native';native.mkdir(mode=0o755)
    try:
        for row,target,old,new in tx._load(journal):
            group,name=row['name'].split('/')
            path=(control if group=='control' else native)/name
            path.write_bytes(new);path.chmod(0o444)
        for name,want in DEPENDENCIES.items():
            path=control/name
            source=CTRL/name
            info=source.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_uid==0 and not info.st_mode&0o022,
                    'untrusted installed dependency: '+name)
            raw=source.read_bytes()
            actual=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
            require(actual==want,'installed dependency differs: '+name)
            path.write_bytes(raw);path.chmod(0o444)
        candidates,roots=selection
        selected=None
        # Compare the original native imports in the same constrained environment
        # before testing modified sources. A baseline failure is not candidate evidence.
        baseline=r"""
import importlib, pathlib, sys
root=pathlib.Path(sys.argv[1])
sys.path[:0]=[str(root),*sys.argv[2:]]
from importlib.util import find_spec
spec=find_spec('ruamel.yaml')
assert spec is not None and spec.origin is not None, 'ruamel.yaml unavailable'
print('R05_RUAMEL_ORIGIN',spec.origin)
for name in ('gateway.run_inbound','gateway.session_authority',
             'gateway.session_automation','gateway.run_goals'):
    module=importlib.import_module(name)
    assert pathlib.Path(module.__file__).resolve()==root.joinpath(*name.split('.')).with_suffix('.py')
print('R05_BASELINE_OK')
print(sys.prefix)
"""
        for python in candidates:
            print('PROBE INTERPRETER',python,flush=True)
            try:
                result=service_probe(python,base,home,baseline,[GW.parent,*roots])
            except RuntimeError:
                print('BASELINE REFUSED: original native modules in isolated environment',flush=True)
                continue
            lines=result.splitlines()
            require(len(lines)>=2 and lines[-2]=='R05_BASELINE_OK','original module origin evidence missing')
            prefix=lines[-1]
            require(prefix.startswith('/home/prime/'),'unexpected interpreter prefix')
            selected=(python,prefix)
            break
        require(selected is not None,'original imports unavailable in isolated runtime; inspect dependency configuration')
        python,prefix=selected
        print('BASELINE PASS: four original native modules',flush=True)
        out=service_probe(python,base,home,PROBE,[GW.parent,control,native,Path(prefix).resolve(),*roots])
        require(out.splitlines()[-1:] == ['R05_IMPORT_OK: 11 exact candidate module origins'],
                'candidate module origin evidence missing')
        print('PRIME INTERPRETER',python,'prefix',prefix,flush=True)
        print(out.splitlines()[-1],flush=True)
    finally:
        # Scratch home is PRIME-owned; shutil.rmtree uses fd-safe traversal on Linux.
        shutil.rmtree(base)

def main(expected,journal):
    require(os.geteuid()==0,'root required')
    prep=load('r05_prep','prepare_production_journal.py')
    for p in (HERE,HERE/'qualify_runtime_boundary.py',HERE/'prepare_production_journal.py',
              HERE/'inspect_maintenance.py',HERE/'rehearse_host_transaction.py',HERE/'deployment_transaction.py'):
        prep.trusted_path(p)
    inspection=load('r05_inspection','inspect_maintenance.py')
    rehearsal=load('r05_rehearsal','rehearse_host_transaction.py')
    journal=Path(journal)
    inspection.main(expected,str(journal))
    before=peer_gate(prep)
    baseline=prep.service_snapshot()
    pid=int(baseline[0]['MainPID']);ticks=inspection.start_time(pid)
    python=interpreter(pid)
    import_gate(rehearsal.tx,journal,python,pwd.getpwnam('prime'))
    require(peer_gate(prep)==before,'peer fence changed')
    require(prep.service_snapshot()==baseline and inspection.start_time(pid)==ticks,'service identity changed')
    inspection.main(expected,str(journal))
    print('PASS: effective peer filesystem fence and isolated candidate import qualification',flush=True)
    print('NO INSTALL: same-UID operational writer exclusion still requires maintenance gate',flush=True)

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('usage: qualify_runtime_boundary.py EXACT_COMMIT PROTECTED_JOURNAL')
    try:main(sys.argv[1],sys.argv[2])
    except Exception as exc:
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
