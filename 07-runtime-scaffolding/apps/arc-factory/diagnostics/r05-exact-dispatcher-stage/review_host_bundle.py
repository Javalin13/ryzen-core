"""Assemble the entire R05 candidate in a private scratch directory.

Run as PRIME, from the exact reviewed checkout, with no live mission active.
No installation, no policy/database provisioning, no service restart, no model
calls and no writes to the live checkout or installed source.
"""
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
FACTORY = HERE.parent.parent
CTRL = Path('/opt/ryz3n-prime-control')
GW = Path('/home/prime/.hermes/hermes-agent/gateway')
DISPATCH_SHA = 'ba62cead2f17f152465822eaa096fb3259183029615a3fe7df4e056995d96777'
STAGED_SHA = '33c9494deb83cb14c8f6bb6b8dc274051c19c3732ffad8464449dc1c1d5b2424'
EXISTING = {
    'master_alignment_guard.py':'3d37d4e19680c35517ec7c45fc8d116b7a709915',
    'worklist_context.py':'2d481e20ff03da8325017fc02dc659cb6f913b33',
    'mission_context_integration.py':'fe11226d7baadefa3a338708e27c2649f4f2d027',
    'mission_context.py':'fedc1c51586e58fb8972bc6047b03e1bb1758868',
}
REVIEWED = {
    'autobridge_native_ingress.py':'15eed9108598cc6c6de8e9275c2627242eb2e167',
    'autobridge_manual_host.py':'ef21419fe8feb00315914efa49bb561f6a20d740',
    'autobridge_auto_host.py':'7424a2ce0ea63372d301759d254c59a11cae5075',
    'autobridge_hermes_route.py':'8dd2b975b0997dbd1a23437941b9ce3590e9f4fc',
    'autobridge_wake.py':'6a92f217f791fbc7afd1dc91db9d61335c1a4ab5',
    'mission_publication_gate.py':'1f4c34356d6fa53bdfc462eaa6e975bd1526bc70',
}


def blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def read(path, root_owned=False):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode), 'not a regular file: '+path.name)
    if root_owned:
        require(st.st_uid == 0 and not st.st_mode & 0o022, 'untrusted installed file: '+path.name)
    return path.read_bytes()


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def output(path, raw):
    compile(raw, path.name, 'exec')
    with path.open('xb') as f:
        f.write(raw)
    print('CANDIDATE', path.name, sha(raw), flush=True)


def git(*args):
    return subprocess.check_output(['/usr/bin/git', *args], stderr=subprocess.PIPE, timeout=60).decode().strip()


def main(expected):
    require(os.geteuid()!=0,'run as PRIME, not root')
    require(re.fullmatch(r'[0-9a-f]{40}',expected) is not None,'exact reviewed commit required')
    require(git('-C',str(FACTORY),'rev-parse','HEAD')==expected,'review checkout differs')
    require(not git('-C',str(FACTORY),'status','--porcelain'),'review checkout is dirty')
    st = CTRL.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode & 0o022,'untrusted control directory')
    for name, want in EXISTING.items():
        raw=read(CTRL/name,True)
        require(blob(raw)==want,'installed dependency differs: '+name+' '+blob(raw))
        print('INSTALLED MATCH',name,want,flush=True)
    require(not os.path.lexists(CTRL/'autowake-canary.json'),'automatic policy already exists; stop')
    original=read(CTRL/'dispatch_freshness.py',True)
    require(sha(original)==DISPATCH_SHA,'installed dispatcher differs')
    # Capture once; no writes to actual installed files.
    native={name:read(GW/name) for name in ('run_inbound.py','session_authority.py','session_automation.py','run_goals.py')}
    print('NATIVE INPUTS',*(name+'='+blob(raw) for name,raw in native.items()),flush=True)
    scratch=Path(tempfile.mkdtemp(prefix='ryz3n-r05-review-'))
    print('REVIEW_SCRATCH',scratch,flush=True)
    control=scratch/'control';control.mkdir(mode=0o700)
    gateway=scratch/'gateway';gateway.mkdir(mode=0o700)
    for name,want in REVIEWED.items():
        raw=read(FACTORY/name)
        require(blob(raw)==want,'review source differs: '+name)
        output(control/name,raw)
    # Apply the already reviewed staging diff only to the scratch dispatcher.
    target=control/'dispatch_freshness.py'
    target.write_bytes(original)
    git('-C',str(control),'init','-q')
    patch_file=HERE/'dispatch_freshness.stage.patch'
    git('-C',str(control),'apply','--check',str(patch_file))
    git('-C',str(control),'apply',str(patch_file))
    staged=target.read_bytes()
    require(sha(staged)==STAGED_SHA,'dispatcher candidate differs')
    compile(staged,target.name,'exec')
    print('CANDIDATE',target.name,sha(staged),flush=True)
    builders={
        'run_inbound.py':load('build_manual_gateway').build(native['run_inbound.py'],native['session_authority.py']),
        'session_authority.py':load('build_manual_write_gate').build(native['session_authority.py']),
        'session_automation.py':load('build_auto_write_gate').build(native['session_automation.py']),
        'run_goals.py':load('build_auto_watcher').build(native['run_goals.py'],native['session_automation.py']),
    }
    for name,raw in builders.items():
        output(gateway/name,raw)
    subprocess.run([sys.executable,'-I','-B',str(HERE/'test_dispatch_stage.py'),str(CTRL/'dispatch_freshness.py')],
                   check=True,timeout=120,cwd=scratch)
    for name,raw in native.items():
        require(read(GW/name)==raw,'installed native source moved during review: '+name)
    require(read(CTRL/'dispatch_freshness.py',True)==original,'installed dispatcher moved during review')
    print('PASS: full installed-source gates, scratch patch/compile and dispatcher fixture tests')
    print('REVIEW ONLY: no installation, automatic policy, database, restart or dispatch')


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('usage: review_host_bundle.py EXACT_REVIEW_COMMIT')
    try:
        main(sys.argv[1])
    except Exception as exc:
        # Never print source text, policy, environment or credentials.
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
