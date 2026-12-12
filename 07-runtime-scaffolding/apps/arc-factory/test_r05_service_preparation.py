"""Test service selection and preparation refusal, without systemd or root."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'/'prepare_production_journal.py'
spec=importlib.util.spec_from_file_location('r05_service_preparation',SOURCE)
prep=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=prep
spec.loader.exec_module(prep)


class ServicePreparationTests(unittest.TestCase):
    def setUp(self):
        self.rows={}
        for i,unit in enumerate((prep.UNIT,*prep.VIOLET)):
            self.rows[unit]={'Id':unit,'LoadState':'loaded','ActiveState':'active',
                'SubState':'running','MainPID':str(101+i),'ControlGroup':'/fixture/'+unit,
                'KillMode':'control-group','Restart':'on-failure','FragmentPath':'/fixture/'+unit,
                'WorkingDirectory':'/fixture','User':'prime' if i!=1 else 'violet'}
        self.commands=[]
        def show(cmd,unit,properties):
            self.commands.append((cmd,unit))
            return {k:self.rows[unit][k] for k in properties}
        def process(pid,uid):
            row=next(r for r in self.rows.values() if r['MainPID']==pid)
            return '/fixture/python','/fixture','0::'+row['ControlGroup']
        for p in (patch.object(prep,'show',side_effect=show),
                  patch.object(prep,'process',side_effect=process),
                  patch.object(prep.pwd,'getpwnam',side_effect=lambda name:types.SimpleNamespace(pw_uid=1001 if name=='prime' else 1002)),
                  patch('builtins.print')):
            p.start();self.addCleanup(p.stop)

    def test_selects_only_prime_user_gateway_and_reads_peers(self):
        snapshot=prep.service_snapshot()
        self.assertEqual(snapshot[0]['Id'],prep.UNIT)
        self.assertEqual([u for _,u in self.commands],[prep.UNIT,*prep.VIOLET])
        self.assertIn('--user',self.commands[0][0])
        self.assertNotIn('--user',self.commands[1][0])

    def test_inactive_gateway_refuses(self):
        self.rows[prep.UNIT]['ActiveState']='inactive'
        with self.assertRaises(RuntimeError):prep.service_snapshot()

    def test_unsafe_kill_mode_refuses(self):
        self.rows[prep.UNIT]['KillMode']='process'
        with self.assertRaises(RuntimeError):prep.service_snapshot()

    def test_shared_cgroup_refuses(self):
        self.rows[prep.VIOLET[0]]['ControlGroup']=self.rows[prep.UNIT]['ControlGroup']
        with self.assertRaises(RuntimeError):prep.service_snapshot()

    def test_inactive_peer_refuses(self):
        self.rows[prep.VIOLET[0]]['ActiveState']='inactive'
        with self.assertRaises(RuntimeError):prep.service_snapshot()

    def test_nonroot_cannot_prepare_production_journal(self):
        with patch.object(prep.os,'geteuid',return_value=1001):
            with self.assertRaises(RuntimeError):prep.main('a'*40,'/fixture')


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.prime=types.SimpleNamespace(pw_name='prime',pw_uid=1001,pw_gid=1001)
        self.group=types.SimpleNamespace(gr_name='prime',gr_gid=1001,gr_mem=[])
        self.meta={'uid':1001,'gid':1001,'mode':0o664}

    def test_exact_observed_gateway_mode_allowed_for_preparation(self):
        prep.validate_metadata('gateway','run_inbound.py',self.meta,self.prime)

    def test_gateway_other_write_or_wrong_identity_refused(self):
        for changed in ({'mode':0o666},{'gid':997},{'uid':0},{'mode':0o775},{'mode':0o644}):
            with self.subTest(changed=changed), self.assertRaises(RuntimeError):
                prep.validate_metadata('gateway','run_inbound.py',self.meta|changed,self.prime)

    def test_control_guard_not_weakened(self):
        prep.validate_metadata('control','dispatch_freshness.py',{'uid':0,'gid':0,'mode':0o644},self.prime)
        for meta in (self.meta,{'uid':0,'gid':1001,'mode':0o664}):
            with self.assertRaises(RuntimeError):
                prep.validate_metadata('control','dispatch_freshness.py',meta,self.prime)

    def test_private_primary_group_accepted(self):
        with patch.object(prep.grp,'getgrgid',return_value=self.group), \
             patch.object(prep.grp,'getgrall',return_value=[self.group]), \
             patch.object(prep.pwd,'getpwall',return_value=[self.prime]):
            prep.prime_private_group(self.prime)

    def test_extra_primary_group_account_refused(self):
        extra=types.SimpleNamespace(pw_name='other',pw_gid=1001)
        with patch.object(prep.grp,'getgrgid',return_value=self.group), \
             patch.object(prep.grp,'getgrall',return_value=[self.group]), \
             patch.object(prep.pwd,'getpwall',return_value=[self.prime,extra]), \
             self.assertRaises(RuntimeError):
            prep.prime_private_group(self.prime)

    def test_extra_supplementary_group_member_refused(self):
        alias=types.SimpleNamespace(gr_name='alias',gr_gid=1001,gr_mem=['other'])
        with patch.object(prep.grp,'getgrgid',return_value=self.group), \
             patch.object(prep.grp,'getgrall',return_value=[self.group,alias]), \
             patch.object(prep.pwd,'getpwall',return_value=[self.prime]), \
             self.assertRaises(RuntimeError):
            prep.prime_private_group(self.prime)

    def test_observed_gateway_directory_and_unsafe_drift(self):
        gw=types.SimpleNamespace(resolve=lambda:gw,lstat=lambda:types.SimpleNamespace(
            st_mode=0o40775,st_uid=1001,st_gid=1001,st_dev=1,st_ino=2))
        with patch.object(prep.os,'listxattr',return_value=[]):
            self.assertEqual(prep.gateway_directory(gw,self.prime),(1,2,1001,1001,0o775))
            gw.lstat=lambda:types.SimpleNamespace(st_mode=0o40777,st_uid=1001,st_gid=1001,st_dev=1,st_ino=2)
            with self.assertRaises(RuntimeError):
                prep.gateway_directory(gw,self.prime)


if __name__=='__main__':unittest.main()
