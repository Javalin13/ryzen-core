"""Maintenance transaction sequencing and fail-closed recovery fixtures.

No systemd, live source, native provider or Owner operation in tests.
"""
from datetime import datetime,timezone,timedelta
import importlib.util
from pathlib import Path
import sys
import unittest

DIR=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'
def load(name):
    spec=importlib.util.spec_from_file_location(name,DIR/(name+'.py'))
    mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod
    spec.loader.exec_module(mod);return mod

maintenance=load('production_maintenance')
inspection=load('inspect_maintenance')


class Transaction:
    def __init__(self):
        self.state='old';self.calls=[];self.fail_apply=False;self.drift=False
    def inspect(self,journal):
        if self.drift:raise ValueError('unknown drift')
        return (('one',self.state),)
    def apply(self,journal):
        self.calls.append('apply')
        self.state='new'
        if self.fail_apply:raise OSError()
        return self.inspect(journal)
    def rollback(self,journal):
        self.calls.append('rollback');self.state='old'
        return self.inspect(journal)


class Host:
    def __init__(self,tx):
        self.tx=tx;self.running=True;self.drain=False;self.original=True
        self.calls=[];self.fail=set();self.stop_count=0;self.start_count=0
    def preflight(self,journal):
        if 'preflight' in self.fail:raise RuntimeError('preflight')
    def record(self,state):self.calls.append(state)
    def begin_drain(self):self.drain=True
    def drained(self):return self.drain and 'drain' not in self.fail
    def peers_unchanged(self):return 'peers' not in self.fail
    def stop_prime(self):
        self.stop_count+=1
        self.running=False
    def exclusive_stopped(self):return not self.running and 'exclusive' not in self.fail
    def disabled(self):return 'enabled' not in self.fail
    def imports_qualified(self,state):return 'imports_'+state not in self.fail
    def start_prime(self):
        self.start_count+=1
        self.running=True
        self.original=self.tx.state=='old'
    def drained_health(self,state):
        return self.running and self.drain and 'drained_'+state not in self.fail
    def end_drain(self):self.drain=False
    def serving_health(self,state):
        return self.running and not self.drain and 'serving_'+state not in self.fail
    def original_running(self):return self.running and self.original


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tx=Transaction();self.host=Host(self.tx)
    def invoke(self):return maintenance.install(self.tx,'fixture',self.host)

    def test_install_disabled_and_exact_order(self):
        self.assertEqual(self.invoke().state,'installed_disabled')
        self.assertEqual(self.tx.state,'new')
        self.assertEqual(self.host.stop_count,1)
        self.assertEqual(self.host.start_count,1)
        self.assertFalse(self.host.drain)
        self.assertEqual(self.tx.calls,['apply'])
        self.assertEqual(self.host.calls,[
            'begin','stop_requested','stopped','candidate_installed',
            'candidate_start_requested','candidate_drained_healthy','installed_disabled'])

    def test_preflight_refuses_before_service_change(self):
        self.host.fail.add('preflight')
        with self.assertRaises(RuntimeError):self.invoke()
        self.assertEqual(self.host.stop_count,0)
        self.assertEqual(self.host.calls,[])
        self.assertEqual(self.tx.calls,[])

    def test_unconfirmed_drain_keeps_original_running(self):
        self.host.fail.add('drain')
        self.assertEqual(self.invoke().state,'unchanged')
        self.assertEqual(self.host.stop_count,0)
        self.assertEqual(self.tx.calls,[])
        self.assertFalse(self.host.drain)

    def test_partial_apply_rolls_back_before_restart(self):
        self.tx.fail_apply=True
        self.assertEqual(self.invoke().state,'rolled_back')
        self.assertEqual(self.tx.calls,['apply','rollback'])
        self.assertEqual(self.tx.state,'old')
        self.assertEqual(self.host.start_count,1)

    def test_candidate_import_failure_rolls_back(self):
        self.host.fail.add('imports_new')
        self.assertEqual(self.invoke().state,'rolled_back')
        self.assertEqual(self.tx.state,'old')

    def test_candidate_health_failure_drains_again_before_rollback(self):
        self.host.fail.add('drained_new')
        self.assertEqual(self.invoke().state,'rolled_back')
        self.assertEqual(self.host.stop_count,2)
        self.assertEqual(self.host.start_count,2)

    def test_candidate_serving_failure_reengages_drain(self):
        self.host.fail.add('serving_new')
        self.assertEqual(self.invoke().state,'rolled_back')
        self.assertEqual(self.host.stop_count,2)
        self.assertFalse(self.host.drain)

    def test_unknown_drift_preserved(self):
        def changed(journal):
            self.tx.drift=True
            raise OSError()
        self.tx.apply=changed
        self.assertEqual(self.invoke().state,'recovery_required')
        self.assertEqual(self.tx.calls,[])
        self.assertEqual(self.host.start_count,0)

    def test_unconfirmed_writer_exclusion_never_applies(self):
        self.host.fail.add('exclusive')
        self.assertEqual(self.invoke().state,'recovery_required')
        self.assertEqual(self.tx.calls,[])
        self.assertEqual(self.host.start_count,0)

    def test_enabled_policy_blocks_mutation(self):
        self.host.fail.add('enabled')
        self.assertEqual(self.invoke().state,'recovery_required')
        self.assertEqual(self.tx.calls,[])
        self.assertEqual(self.host.start_count,0)

    def test_original_restart_failure_preserves_recovery(self):
        self.host.fail.update(('imports_new','drained_old'))
        self.assertEqual(self.invoke().state,'recovery_required')
        self.assertEqual(self.tx.state,'old')
        self.assertTrue(self.host.drain)


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.home=Path('/fixture')
        self.record={'pid':123,'start_time':456,'hermes_home':str(self.home),
            'updated_at':self.now.isoformat(),'gateway_state':'running','active_agents':0,
            'platforms':{'telegram':{'state':'connected'}}}
    def inspect(self):
        return inspection.runtime_health(self.record,123,456,self.home,self.now)
    def test_status_uses_current_identity_and_aggregate_work(self):
        self.record['active_agents']=3
        self.assertEqual(self.inspect(),{'state':'running','active_work_count':3,'telegram_connected':True})
    def test_stale_pid_reuse_home_or_heartbeat_refused(self):
        for key,value in [('pid',124),('start_time',457),('hermes_home','/other'),
                          ('updated_at',(self.now-timedelta(seconds=121)).isoformat())]:
            old=self.record[key];self.record[key]=value
            with self.assertRaises(RuntimeError):self.inspect()
            self.record[key]=old
    def test_unknown_active_work_not_assumed_idle(self):
        self.record['active_agents']=None
        with self.assertRaises(RuntimeError):self.inspect()
    def test_degraded_telegram_reported_not_healthy(self):
        self.record['gateway_state']='degraded'
        self.record['platforms']['telegram']['state']='retrying'
        self.assertFalse(self.inspect()['telegram_connected'])


if __name__=='__main__':unittest.main()
