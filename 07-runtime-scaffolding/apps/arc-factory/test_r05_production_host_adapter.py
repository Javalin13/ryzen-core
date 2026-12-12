"""Adapter contract tests; no service, policy or live file mutation."""
import importlib.util
from pathlib import Path
import types
import unittest
from unittest.mock import Mock

path=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'/'production_host_adapter.py'
spec=importlib.util.spec_from_file_location('r05_host_adapter',path)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.service=Mock(original_pid=1,original_ticks=2)
        self.service.identity.return_value=True
        self.service.stopped.return_value=True
        self.service.await_new_identity.return_value=(3,4)
        self.writer=Mock(return_value=True)
        self.peer=Mock(return_value=True)
        self.disabled=Mock(return_value=True)
        self.probe=Mock(return_value=True)
        self.record=Mock()
        self.journal=Mock()
        self.drains=[]
        def factory(pid,ticks):
            d=Mock(raw=None)
            d.identity.return_value=True
            d.status.return_value=({'state':'running','telegram_connected':True,'active_work_count':0},10)
            def begin():d.raw=b'owned'
            def clear():d.raw=None
            d.begin.side_effect=begin;d.clear.side_effect=clear
            d.wait.return_value=True
            self.drains.append(d)
            return d
        self.host=module.ProductionHost(service=self.service,make_drain=factory,
            record=self.record,journal_check=self.journal,writer_gate=self.writer,
            peer_gate=self.peer,disabled=self.disabled,import_probe=self.probe)
    def test_preflight_validates_journal_and_explicit_gates(self):
        self.host.preflight('journal')
        self.journal.assert_called_once_with('journal')
        self.writer.assert_called_once_with('preflight')
    def test_writer_refusal_does_not_stop(self):
        self.writer.return_value=False
        with self.assertRaises(RuntimeError):self.host.preflight('journal')
        self.service.stop.assert_not_called()
        self.assertFalse(self.host.exclusive_stopped())
    def test_empty_cgroup_not_sufficient(self):
        self.peer.return_value=False
        self.assertFalse(self.host.exclusive_stopped())
        self.assertFalse(self.host.imports_qualified('new'))
        self.probe.assert_not_called()
    def test_owned_drain_transfers_to_new_process(self):
        self.host.begin_drain()
        self.host.start_prime()
        self.assertEqual((self.host.pid,self.host.ticks),(3,4))
        self.assertEqual(self.host.drain.raw,b'owned')
        self.service.await_native_status.assert_called_once_with(3,4)
        self.host.end_drain()
        self.assertIsNone(self.host.drain.raw)
        self.assertTrue(self.host.serving_health('new'))
    def test_policy_blocks_start_and_import(self):
        self.host.begin_drain()
        self.disabled.return_value=False
        self.assertFalse(self.host.imports_qualified('new'))
        with self.assertRaises(RuntimeError):self.host.start_prime()
        self.service.start.assert_not_called()
    def test_active_work_blocks_stop(self):
        self.host.begin_drain()
        self.host.drain.status.return_value=({'state':'draining','active_work_count':1,'telegram_connected':True},11)
        with self.assertRaises(RuntimeError):self.host.stop_prime()
        self.service.stop.assert_not_called()
    def test_successful_stop_requires_verified_draining(self):
        self.host.begin_drain()
        self.host.drain.status.return_value=({'state':'draining','active_work_count':0,'telegram_connected':True},11)
        self.host.stop_prime()
        self.service.stop.assert_called_once()
    def test_failed_native_poll_retains_new_identity(self):
        self.host.begin_drain()
        self.service.await_native_status.side_effect=RuntimeError()
        with self.assertRaises(RuntimeError):self.host.start_prime()
        self.assertEqual((self.host.pid,self.host.ticks),(3,4))
        self.assertEqual(self.host.drain.raw,b'owned')

if __name__=='__main__':unittest.main()
