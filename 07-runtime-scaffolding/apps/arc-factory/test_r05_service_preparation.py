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


if __name__=='__main__':unittest.main()
