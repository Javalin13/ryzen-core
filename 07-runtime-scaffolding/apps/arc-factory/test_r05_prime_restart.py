"""Restart sequencing tests; no actual service or VPS access."""
from datetime import datetime,timezone
import importlib.util
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

PATH=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'/'rehearse_prime_restart.py'
spec=importlib.util.spec_from_file_location('r05_restart',PATH)
r=importlib.util.module_from_spec(spec);sys.modules[spec.name]=r;spec.loader.exec_module(r)

class Drain:
    def __init__(self):
        self.raw=None;self.calls=[];self.refuse=False;self.healthy=True
    def status(self):
        return {'state':'running' if self.raw is None else 'draining',
            'active_work_count':0,'telegram_connected':self.healthy},datetime.now(timezone.utc)
    def begin(self):self.calls.append('begin');self.raw=b'owned'
    def wait(self,*args,**kw):self.calls.append(args[0]);return not self.refuse
    def clear(self):self.calls.append('clear');self.raw=None
    def identity(self):return True

class Service:
    def __init__(self):
        self.calls=[];self.down=False;self.fail_stop=False;self.fail_start=False
    def stop(self):
        self.calls.append('stop')
        if self.fail_stop:raise RuntimeError('uncertain stop')
        self.down=True
    def stopped(self):return self.down
    def start(self):
        self.calls.append('start')
        if self.fail_start:raise RuntimeError('start refused')
        self.down=False
    def await_new_identity(self):return 2,3
    def await_native_status(self,*args):self.calls.append('native status')

class RestartTests(unittest.TestCase):
    def setUp(self):
        self.s=Service();self.d=Drain();self.n=Drain();self.records=[]
    def invoke(self,check=lambda:None):
        return r.restart_original(self.s,self.d,lambda *a:self.records.append(a[0]),check,lambda *a:self.n)
    def test_exact_restart_order(self):
        self.assertTrue(self.invoke())
        self.assertEqual(self.s.calls,['stop','start','native status'])
        self.assertEqual(self.records,['begin','drain_owned','stop_requested','stopped','start_requested','new_process_drained','original_restarted_healthy'])
        self.assertIsNone(self.d.raw)
    def test_refused_drain_never_stops(self):
        self.d.refuse=True
        with self.assertRaises(RuntimeError):self.invoke()
        self.assertEqual(self.s.calls,[])
        self.assertIsNone(self.d.raw)
    def test_uncertain_stop_never_blindly_starts(self):
        self.s.fail_stop=True
        with self.assertRaises(RuntimeError):self.invoke()
        self.assertEqual(self.s.calls,['stop'])
        self.assertIn('operator_health_review_required',self.records)
    def test_new_process_unhealthy_no_second_stop(self):
        self.n.refuse=True
        with self.assertRaises(RuntimeError):self.invoke()
        self.assertEqual(self.s.calls,['stop','start','native status'])
        self.assertIsNone(self.d.raw)
    def test_initial_drift_no_drain(self):
        def fail():raise ValueError('drift')
        with self.assertRaises(ValueError):self.invoke(fail)
        self.assertEqual(self.s.calls,[])
        self.assertEqual(self.d.calls,[])
    def test_service_start_only_from_confirmed_inactive(self):
        s=object.__new__(r.PrimeService)
        s.command=['systemctl','--user'];s.prep=types.SimpleNamespace(UNIT='hermes-gateway.service')
        s.stopped=lambda:False
        with patch.object(r.subprocess,'run') as run:
            with self.assertRaises(RuntimeError):s.start()
            run.assert_not_called()
    def test_service_targets_only_prime_unit(self):
        s=object.__new__(r.PrimeService)
        s.command=['systemctl','--user'];s.prep=types.SimpleNamespace(UNIT='hermes-gateway.service')
        s.stopped=lambda:True
        with patch.object(r.subprocess,'run') as run:
            s.stop();s.start()
        self.assertEqual([x.args[0] for x in run.call_args_list],
            [['systemctl','--user','stop','hermes-gateway.service'],['systemctl','--user','start','hermes-gateway.service']])
    def test_stopped_requires_empty_cgroup_and_clean_result(self):
        s=object.__new__(r.PrimeService)
        s.prep=types.SimpleNamespace(UNIT='hermes-gateway.service');s.group='/fixture'
        row={'Id':'hermes-gateway.service','LoadState':'loaded','ActiveState':'inactive',
             'SubState':'dead','MainPID':'0','Result':'success'}
        s.show=lambda:row
        with patch.object(r,'cgroup_empty',return_value=True):
            self.assertTrue(s.stopped())
            row['Result']='timeout'
            self.assertFalse(s.stopped())
        row['Result']='success'
        with patch.object(r,'cgroup_empty',return_value=False):
            self.assertFalse(s.stopped())

if __name__=='__main__':unittest.main()
