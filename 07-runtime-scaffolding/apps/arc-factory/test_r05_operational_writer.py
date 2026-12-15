"""Operational boundary and installed-import contract fixtures."""
import importlib.util
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'
def load(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
w=load('operational_writer_gate')
i=load('install_disabled')

class WriterTests(unittest.TestCase):
    def setUp(self):
        self.gateway=w.USER_ROOT+'/app.slice/hermes-gateway.service'
        self.peer='/system.slice/ryz3n-violet-bridge-prime.service'
        self.service=Mock(group=self.gateway,command=['systemctl','--user'])
        self.service.stopped.return_value=True
        self.peers=(('peer','3',self.peer,(3,)),)
        self.rows=((1,w.USER_ROOT+'/init.scope','/usr/lib/systemd/systemd',10),
                   (2,self.gateway,'/home/prime/python',20),
                   (3,self.peer,'/usr/bin/python3',30))
    def test_gateway_allowed_only_before_stop(self):
        self.assertEqual(w.classify(self.rows[1][:3],self.gateway,[self.peer],'preflight'),'gateway')
        with self.assertRaises(RuntimeError):w.classify(self.rows[1][:3],self.gateway,[self.peer],'stopped')
    def test_unknown_session_refused(self):
        with self.assertRaises(RuntimeError):w.classify((99,'/user.slice/session.scope','/usr/bin/python3'),self.gateway,[self.peer],'stopped')
    def test_infrastructure_requires_trusted_binary(self):
        row=self.rows[0][:3]
        self.assertEqual(w.classify(row,self.gateway,[self.peer],'stopped',lambda p:True),'infrastructure')
        with self.assertRaises(RuntimeError):w.classify(row,self.gateway,[self.peer],'stopped',lambda p:False)
    def test_active_timer_refused(self):
        with patch.object(w.subprocess,'check_output',return_value='work.timer loaded active waiting\n'):
            with self.assertRaises(RuntimeError):w.active_units([])
    def test_unreviewed_active_service_refused(self):
        with patch.object(w.subprocess,'check_output',return_value='unknown.service loaded active running\n'):
            with self.assertRaises(RuntimeError):w.active_units([])
    def test_known_infrastructure_units(self):
        with patch.object(w.subprocess,'check_output',return_value='gpg-agent.socket loaded active listening\nhermes-gateway.service loaded active running\nx.service loaded inactive dead\n'):
            self.assertEqual(w.active_units([]),('gpg-agent.socket','hermes-gateway.service'))
    def test_stopped_inventory_refuses_unexpected_gateway_process(self):
        with patch.object(w,'active_units',return_value=()),patch.object(w,'relevant_processes',return_value=self.rows[1:]):
            with self.assertRaises(RuntimeError):w.inventory(self.service,self.peers,'stopped')
    def test_writer_set_drift_refused(self):
        with patch.object(w,'active_units',return_value=('hermes-gateway.service',)),patch.object(w,'relevant_processes',side_effect=[self.rows[1:],self.rows[1:2]]):
            with self.assertRaises(RuntimeError):w.inventory(self.service,self.peers,'preflight')
    def test_stopped_peer_only_inventory(self):
        with patch.object(w,'active_units',return_value=()),patch.object(w,'relevant_processes',return_value=self.rows[2:]):
            self.assertEqual(w.inventory(self.service,self.peers,'stopped'),{'peer':1})

class ExecutorTests(unittest.TestCase):
    def test_guarded_transaction_passes_guard_to_apply_and_rollback(self):
        tx=Mock();guard=Mock(return_value=True)
        g=i.GuardedTransaction(tx,guard)
        g.apply('j');g.rollback('j');g.inspect('j')
        tx.apply.assert_called_once_with('j',guard=guard)
        tx.rollback.assert_called_once_with('j',guard=guard)
        tx.inspect.assert_called_once_with('j')
    def test_probe_is_valid_python(self):
        compile(i.DIRECT_PROBE,'direct-import-probe','exec')
    def test_import_wrong_state_never_launches(self):
        q=Mock();tx=Mock()
        tx.inspect.return_value=(('one','old'),)
        with self.assertRaises(RuntimeError):i.installed_imports(q,tx,'j',None,None,'new')
        q.service_probe.assert_not_called()
    def test_no_root_or_implicit_mode(self):
        with patch.object(i.os,'geteuid',return_value=1001):
            with self.assertRaises(RuntimeError):i.main('x','j','--apply')
        with patch.object(i.os,'geteuid',return_value=0):
            with self.assertRaises(RuntimeError):i.main('x','j','')
if __name__=='__main__':unittest.main()
