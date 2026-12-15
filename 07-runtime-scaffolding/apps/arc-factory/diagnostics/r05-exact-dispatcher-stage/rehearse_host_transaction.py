"""Rehearse the exact 11-file R05 installation/rollback on scratch copies.

Run as PRIME with the preserved scratch bundle from the 11 December review.
Read-only with respect to live installation, service and policy. This is not
the production installer; no live destination is passed to the transaction.
"""
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r05_deployment_transaction',HERE/'deployment_transaction.py')
tx=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=tx
spec.loader.exec_module(tx)

CONTROL=Path('/opt/ryz3n-prime-control')
GATEWAY=Path('/home/prime/.hermes/hermes-agent/gateway')
# Fixed identities from PR #18 head 5d8179b1 and the actual VPS review.
MANIFEST=(
 ('control','autobridge_native_ingress.py',None,'b29d946b8c0dfb05b75fbc4522fa7f6873f859df656c17c06a0cae3b68086ee4'),
 ('control','autobridge_manual_host.py',None,'36a3a0491e820510079afac01f321e66b0e6a01386587710132675a0ba0d0d58'),
 ('control','autobridge_auto_host.py',None,'76ca5092b7834379344953be8a2b46c0c7285c418ce15e4ebad4ac99a4e1c775'),
 ('control','autobridge_hermes_route.py',None,'e869eaf883add5e0b51b62e2174c00aa41ec3efe7a6bf7a96aa8d3b5d6658180'),
 ('control','autobridge_wake.py',None,'c3c3ca88c2e4708fb9514022837ca107c5285ec39588ccb6517d40117f83799b'),
 ('control','mission_publication_gate.py',None,'fb7a1cf6446e1e9153317661b4eec7787573dead5f0c18aa8d6a9153c5ef927f'),
 ('control','dispatch_freshness.py','sha256:ba62cead2f17f152465822eaa096fb3259183029615a3fe7df4e056995d96777','33c9494deb83cb14c8f6bb6b8dc274051c19c3732ffad8464449dc1c1d5b2424'),
 ('gateway','run_inbound.py','sha256:92fd5dafcac582f48ee024ac6fb0116a36ff5ea9d87072c2c66497cc8224c021','e250ab54c9967f9125719bb34926960ce427d7a69593fd53f5c32babd81e0cc9'),
 ('gateway','session_authority.py','git:68699d28367bc938836b2818b3ba4c63281da6b7','5d1c249e909bb12dbec6cfeb00736dc20975e5810ffef888c13e0aaf2b8dfc47'),
 ('gateway','session_automation.py','git:d7a26b46fa110e12ef3757249a2e594626cdea94','b5e8ea471d28b3b90fcfaceb60ec5f141bccfd7bb52554e5247c590c5b04cdf7'),
 ('gateway','run_goals.py','git:9ed33b92517af0a48f47811572d7ba5821983883','9eeae377c6331c0d89646c531ffcee390867817031c8380d9649dd4821ee8df8'),
)


def require(ok,why):
    if not ok:raise RuntimeError(why)


def main(bundle):
    require(os.geteuid()!=0,'run as PRIME, not root')
    bundle=Path(bundle).resolve()
    st=bundle.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.geteuid() and not st.st_mode & 0o077,
            'review bundle must be private and PRIME-owned')
    roots={'control':CONTROL,'gateway':GATEWAY}
    for path in roots.values():
        require(path.resolve()==path and path.is_dir(),'unexpected installed directory: '+path.name)
    require(not os.path.lexists(CONTROL/'autowake-canary.json'),'automatic policy already exists')
    require(not os.path.lexists(CONTROL/'manual_consume.blob'),'manual policy already exists; review first')
    snapshots=[]
    for group,name,old,new in MANIFEST:
        live=roots[group]/name
        before,meta=tx._regular(live)
        after,_=tx._regular(bundle/group/name)
        require((old is None and before is None) or tx.matches(before,old),'unexpected installed target: '+name)
        require(tx.matches(after,'sha256:'+new),'unexpected reviewed candidate: '+name)
        # The current transaction preserves bytes/uid/gid/mode, not ACL/xattrs.
        if before is not None:
            require(not os.listxattr(live,follow_symlinks=False),'extended metadata needs separate review: '+name)
        snapshots.append((group,name,old,new,before,meta,after))
        print('INPUT MATCH',group,name,flush=True)
    scratch=Path(tempfile.mkdtemp(prefix='ryz3n-r05-rollback-rehearsal-'))
    print('REHEARSAL',scratch,flush=True)
    targets=scratch/'targets'
    candidates=scratch/'candidates'
    for root in (targets,candidates):
        root.mkdir(mode=0o700)
        for group in roots:(root/group).mkdir(mode=0o700)
    entries=[]
    for group,name,old,new,before,meta,after in snapshots:
        target=targets/group/name
        candidate=candidates/group/name
        if before is not None:
            target.write_bytes(before)
            # Owner is PRIME in the rehearsal, not the live owner; keep mode.
            target.chmod(meta['mode'])
        candidate.write_bytes(after)
        entries.append(tx.Replacement(group+'/'+name,target,candidate,old,'sha256:'+new))
    journal=tx.prepare(entries,scratch/'journal')
    require(all(state=='new' for _,state in tx.apply(journal)),'candidate readback failed')
    print('PASS: 11 scratch file replacements and exact readback',flush=True)
    require(all(state=='old' for _,state in tx.rollback(journal)),'rollback readback failed')
    require(all(state=='old' for _,state in tx.rollback(journal)),'rollback not idempotent')
    for group,name,_,_,before,meta,_ in snapshots:
        require(tx._regular(roots[group]/name)==(before,meta),'live source moved during rehearsal: '+name)
    print('PASS: exact originals restored, new files absent, repeat rollback safe')
    print('REHEARSAL ONLY: no live writes, policy, database, restart, permission change or dispatch')


if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('usage: rehearse_host_transaction.py PRIVATE_REVIEW_BUNDLE')
    try:main(sys.argv[1])
    except Exception as exc:
        print('BLOCKED:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
