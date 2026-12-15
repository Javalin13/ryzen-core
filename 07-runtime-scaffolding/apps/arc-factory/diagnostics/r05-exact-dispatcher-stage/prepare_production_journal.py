"""Root-side preparation of the actual reviewed R05 rollback journal.

No service stop, source replacement, policy or database provisioning. The only
writes are a root-private maintenance journal, outside PRIME's writable home.
Run from an independently hash-pinned root-owned checkout, not PRIME's scratch.
A separate reviewed maintenance executor is required for actual installation.
"""
import grp
import importlib.util
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
BASE=Path('/var/lib/ryz3n-r05-maintenance')
UNIT='hermes-gateway.service'
VIOLET=('hermes-violet-gateway.service','ryz3n-violet-bridge-prime.service')


def require(ok,why):
    if not ok:raise RuntimeError(why)


def trusted_path(path):
    path=Path(path)
    require(path.is_absolute() and path.resolve()==path,'noncanonical trusted path')
    for item in (path,*path.parents):
        st=item.lstat()
        require(st.st_uid==0 and not st.st_mode & 0o022,'untrusted root path: '+item.name)


def load(name,file):
    spec=importlib.util.spec_from_file_location(name,HERE/file)
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return module


def show(cmd,unit,properties):
    args=cmd+['show',unit,'--no-pager']+['--property='+p for p in properties]
    raw=subprocess.check_output(args,stderr=subprocess.PIPE,timeout=20,text=True)
    data=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
    require(set(properties)<=data.keys(),'incomplete systemd service properties')
    return data


def process(pid,uid):
    require(pid.isdecimal() and int(pid)>1,'missing running service PID')
    base=Path('/proc')/pid
    require(base.stat().st_uid==uid,'service PID owner differs')
    return os.readlink(base/'exe'),os.readlink(base/'cwd'),(base/'cgroup').read_text()


def service_snapshot():
    prime=pwd.getpwnam('prime')
    uid=prime.pw_uid
    cmd=['/usr/sbin/runuser','-u','prime','--','/usr/bin/env',
         'XDG_RUNTIME_DIR=/run/user/'+str(uid),
         'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/'+str(uid)+'/bus',
         '/usr/bin/systemctl','--user']
    fields=('Id','LoadState','ActiveState','SubState','MainPID','ControlGroup',
            'KillMode','Restart','FragmentPath','WorkingDirectory')
    data=show(cmd,UNIT,fields)
    require(data['Id']==UNIT and data['LoadState']=='loaded'
            and data['ActiveState']=='active' and data['SubState']=='running',
            'PRIME user gateway is not active/running')
    require(data['KillMode'] in ('control-group','mixed'),'unsupported service kill mode')
    exe,cwd,cgroup=process(data['MainPID'],uid)
    require(data['ControlGroup'] and data['ControlGroup'] in cgroup,'PRIME PID not in expected service cgroup')
    # No command line, environment, secrets or route identifiers printed.
    print('PRIME UNIT',data['Id'],'uid',uid,'pid',data['MainPID'],'killmode',data['KillMode'],flush=True)
    print('PRIME PATHS',exe,cwd,'unit',data['FragmentPath'],'working',data['WorkingDirectory'],flush=True)
    peers=[]
    for unit in VIOLET:
        d=show(['/usr/bin/systemctl'],unit,fields+('User',))
        require(d['Id']==unit and d['LoadState']=='loaded' and d['ActiveState']=='active'
                and d['SubState']=='running' and d['MainPID'].isdecimal() and int(d['MainPID'])>1,
                'peer service not active: '+unit)
        peeruid=pwd.getpwnam(d['User'] or 'root').pw_uid
        px,pc,pg=process(d['MainPID'],peeruid)
        require(d['ControlGroup'] and d['ControlGroup'] in pg and d['ControlGroup']!=data['ControlGroup'],
                'peer cgroup not distinct')
        print('PEER UNIT',unit,'uid',peeruid,'pid',d['MainPID'],'exe',px,'cwd',pc,
              'working',d['WorkingDirectory'],flush=True)
        peers.append((unit,d['MainPID'],d['ControlGroup'],px,pc,d['WorkingDirectory']))
    # Distinct cgroups alone do not prove separate imported source trees.
    return (data,exe,cwd,tuple(peers))


def prime_private_group(prime):
    """Check the observed local primary group; not a runtime writer exclusion."""
    require((prime.pw_uid,prime.pw_gid)==(1001,1001),'unexpected PRIME account identity')
    group=grp.getgrgid(prime.pw_gid)
    require(group.gr_name=='prime','unexpected PRIME primary group')
    # Include explicitly listed supplementary members and primary-group accounts.
    members={p.pw_name for p in pwd.getpwall() if p.pw_gid==prime.pw_gid}
    for record in grp.getgrall():
        if record.gr_gid==prime.pw_gid:
            members.update(record.gr_mem)
    members.update(group.gr_mem)
    require(members=={'prime'},'PRIME group is not private in enumerated accounts')


def gateway_directory(gw,prime):
    require(gw.resolve()==gw,'gateway directory is not canonical')
    st=gw.lstat()
    require(stat.S_ISDIR(st.st_mode) and (st.st_uid,st.st_gid,stat.S_IMODE(st.st_mode))==
            (prime.pw_uid,prime.pw_gid,0o775),'unexpected gateway directory metadata')
    require(not os.listxattr(gw,follow_symlinks=False),'gateway directory extended metadata needs review')
    return (st.st_dev,st.st_ino,st.st_uid,st.st_gid,stat.S_IMODE(st.st_mode))


def validate_metadata(group,name,meta,prime):
    if group=='gateway':
        # The four exact source targets are PRIME-owned 0664 on this host.
        # This permits backup preparation only, never proves exclusive writes.
        require(meta=={'uid':prime.pw_uid,'gid':prime.pw_gid,'mode':0o664},
                'unexpected gateway metadata: '+name)
    else:
        require(meta['uid']==0 and not meta['mode'] & 0o022,
                'untrusted control source: '+name)


def main(expected,bundle):
    require(os.geteuid()==0,'root required for protected journal preparation')
    trusted_path(HERE)
    for name in ('deployment_transaction.py','rehearse_host_transaction.py'):
        trusted_path(HERE/name)
    require(re.fullmatch(r'[0-9a-f]{40}',expected) is not None,'exact checkout required')
    git=['/usr/bin/git','-C',str(HERE)]
    require(subprocess.check_output(git+['rev-parse','HEAD'],text=True).strip()==expected,'checkout differs')
    require(not subprocess.check_output(git+['status','--porcelain'],text=True).strip(),'dirty checkout')
    rehearsal=load('r05_rehearsal','rehearse_host_transaction.py')
    tx=rehearsal.tx
    bundle=Path(bundle).resolve()
    st=bundle.lstat()
    prime=pwd.getpwnam('prime')
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==prime.pw_uid and not st.st_mode & 0o077,
            'unexpected reviewed scratch ownership')
    ctrl=rehearsal.CONTROL
    gw=rehearsal.GATEWAY
    require(not os.path.lexists(ctrl/'autowake-canary.json'),'automatic policy already exists')
    require(not os.path.lexists(ctrl/'manual_consume.blob'),'manual policy already exists')
    require(not os.path.lexists(Path(prime.pw_dir)/'.hermes/ryz3n-autobridge'),'claims state already exists; reconcile')
    trusted_path(ctrl)
    before=service_snapshot()
    prime_private_group(prime)
    directory_before=gateway_directory(gw,prime)
    entries=[]
    original_metadata={}
    for group,name,old,new in rehearsal.MANIFEST:
        target=(ctrl if group=='control' else gw)/name
        original,meta=tx._regular(target)
        require((old is None and original is None) or tx.matches(original,old),'installed input differs: '+name)
        if original is not None:
            require(not os.listxattr(target,follow_symlinks=False),'extended metadata requires separate review: '+name)
            validate_metadata(group,name,meta,prime)
        original_metadata[str(target)]=meta
        entries.append(tx.Replacement(group+'/'+name,target,bundle/group/name,old,'sha256:'+new))
    if not BASE.exists():
        BASE.mkdir(mode=0o700)
    trusted_path(BASE)
    require(not BASE.stat().st_mode & 0o077,'maintenance base must be private')
    slot=Path(tempfile.mkdtemp(prefix='prepared-',dir=BASE))
    journal=tx.prepare(entries,slot/'journal')
    require(all(state=='old' for _,state in tx.inspect(journal)),'live original drift after preparation')
    for row,target,_,_ in tx._load(journal):
        require(row['old_meta']==original_metadata[str(target)],'original metadata moved during preparation')
    prime_private_group(prime)
    require(gateway_directory(gw,prime)==directory_before,'gateway directory changed during preparation')
    after=service_snapshot()
    require(before==after,'service topology changed during preparation')
    require(not os.path.lexists(ctrl/'autowake-canary.json') and
            not os.path.lexists(ctrl/'manual_consume.blob'),'policy changed during preparation')
    print('PROTECTED JOURNAL',journal,flush=True)
    print('PASS: 11 exact original/candidate pairs backed up; all targets still original',flush=True)
    print('PREPARED ONLY: no service stop, live replacement, database, policy or dispatch',flush=True)
    print('BLOCKING NEXT GATE: confirm peer source isolation, exclusive maintenance and runtime health/rollback before apply',flush=True)


if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('usage: prepare_production_journal.py EXACT_COMMIT PRIVATE_REVIEW_BUNDLE')
    try:main(sys.argv[1],sys.argv[2])
    except Exception as exc:
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
