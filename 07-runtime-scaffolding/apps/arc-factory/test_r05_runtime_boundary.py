"""Peer sandbox and isolated interpreter probe fixtures, no real systemd calls."""
import importlib.util
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock,patch

SOURCE=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'/'qualify_runtime_boundary.py'
spec=importlib.util.spec_from_file_location('r05_runtime_boundary',SOURCE)
q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)

class PeerTests(unittest.TestCase):
    def setUp(self):
        self.prep=Mock()
        self.rows={}
        for i,unit in enumerate(q.PEERS):
            self.rows[unit]={'Id':unit,'ActiveState':'active','MainPID':str(i+1),
                'ControlGroup':'/fixture/'+unit,'User':'violet' if i==0 else 'prime',
                'ProtectHome':'yes','ProtectSystem':'strict','NoNewPrivileges':'yes',
                'ReadWritePaths':'/var/lib/violet /var/lib/violet/founder-conversation' if i==0 else ''}
        self.prep.show.side_effect=lambda cmd,unit,fields:self.rows[unit]
    def gate(self):
        with patch.object(q,'group_pids',side_effect=lambda group:{1} if group.endswith(q.PEERS[0]) else {2}), \
             patch.object(q,'process_fence') as fence,patch('builtins.print'):
            result=q.peer_gate(self.prep)
        self.assertEqual(fence.call_count,2)
        return result
    def test_exact_peer_settings_and_process_sets(self):
        self.assertEqual(len(self.gate()),2)
    def test_missing_home_protection_refused(self):
        self.rows[q.PEERS[1]]['ProtectHome']='no'
        with self.assertRaises(RuntimeError):self.gate()
    def test_unexpected_peer_write_exception_refused(self):
        self.rows[q.PEERS[1]]['ReadWritePaths']='/home/prime'
        with self.assertRaises(RuntimeError):self.gate()
    def test_peer_main_pid_must_be_in_cgroup(self):
        self.rows[q.PEERS[1]]['MainPID']='99'
        with self.assertRaises(RuntimeError):self.gate()

class EffectiveFenceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.proc=Path(tmp.name)/'proc';self.p=self.proc/'42'
        (self.p/'fd').mkdir(parents=True)
        (self.p/'root'/q.CTRL.relative_to('/')).mkdir(parents=True)
        (self.p/'status').write_text('CapEff:\t0000000000000000\nNoNewPrivs:\t1\n')
        self.patcher=patch.object(q,'Path',side_effect=lambda value:self.proc if value=='/proc' else Path(value))
        self.patcher.start();self.addCleanup(self.patcher.stop)
        self.flags=os.ST_RDONLY
        p=patch.object(q.os,'statvfs',side_effect=lambda path:types.SimpleNamespace(f_flag=self.flags))
        p.start();self.addCleanup(p.stop)
    def test_hidden_gateway_readonly_control_passes(self):
        q.process_fence(42)
    def test_visible_gateway_refuses(self):
        (self.p/'root'/q.GW.relative_to('/')).mkdir(parents=True)
        with self.assertRaises(RuntimeError):q.process_fence(42)
    def test_writable_control_refuses(self):
        self.flags=0
        with self.assertRaises(RuntimeError):q.process_fence(42)
    def test_retained_source_descriptor_refuses(self):
        (self.p/'fd'/'9').symlink_to(q.GW/'run_inbound.py')
        with self.assertRaises(RuntimeError):q.process_fence(42)
    def test_capability_or_privilege_drift_refuses(self):
        for status in ('CapEff:\t1\nNoNewPrivs:\t1\n','CapEff:\t0\nNoNewPrivs:\t0\n'):
            (self.p/'status').write_text(status)
            with self.assertRaises(RuntimeError):q.process_fence(42)

class ProbeTests(unittest.TestCase):
    def test_candidate_probe_is_valid_python(self):
        compile(q.PROBE,'candidate-probe','exec')
    def test_service_probe_uses_nonroot_clean_env_network_and_write_boundary(self):
        with patch.object(q.subprocess,'run',return_value=types.SimpleNamespace(
            returncode=0,stdout='OK\n',stderr='')) as run:
            self.assertEqual(q.service_probe('/fixture/python',Path('/fixture'),Path('/fixture/home'),'print("OK")',[]),'OK')
        cmd=run.call_args.args[0]
        for flag in ('--uid=prime','--property=PrivateNetwork=yes','--property=ProtectSystem=strict',
                     '--property=ProtectHome=read-only','--property=ReadWritePaths=/fixture/home',
                     '--property=NoNewPrivileges=yes','-i','-I','-B'):
            self.assertIn(flag,cmd)
    def test_nonzero_probe_never_passes_or_prints_raw_error(self):
        with patch.object(q.subprocess,'run',return_value=types.SimpleNamespace(
            returncode=1,stdout='R05_IMPORT_OK: 11 exact candidate module origins',stderr='secret-value')),\
             patch('builtins.print') as output:
            with self.assertRaises(RuntimeError):
                q.service_probe('/fixture/python',Path('/fixture'),Path('/fixture/home'),'pass',[])
            self.assertNotIn('secret-value',str(output.call_args_list))

class InterpreterSelectionTests(unittest.TestCase):
    def test_virtualenv_alias_preferred_without_resolving_prefix(self):
        virtual=Path('/home/prime/runtime/venv/bin/python')
        argv=Path('/home/prime/tools/python')
        with patch.object(Path,'is_file',return_value=True), \
             patch.object(q.os.path,'samefile',return_value=True):
            candidates=q.interpreter_candidates(argv,[str(argv)],
                {'VIRTUAL_ENV':'/home/prime/runtime/venv','PATH':'/home/prime/runtime/venv/bin:/usr/bin'})
        self.assertEqual(candidates[0],virtual)
        self.assertEqual(candidates.count(virtual),1)
        self.assertIn(argv,candidates)
        self.assertNotIn(Path('/usr/bin/python'),candidates)

    def test_unmatched_interpreter_never_selected(self):
        with patch.object(Path,'is_file',return_value=True), \
             patch.object(q.os.path,'samefile',return_value=False):
            self.assertEqual(q.interpreter_candidates('/fixture/python',
                ['/home/prime/python'],{'PATH':'/home/prime/bin'}),())

    def test_path_candidates_are_bound_to_actual_executable(self):
        with patch.object(Path,'is_file',return_value=True), \
             patch.object(q.os.path,'samefile',side_effect=lambda a,b:a==Path('/home/prime/tools/bin/python')):
            result=q.interpreter_candidates('/fixture/python',['/home/prime/other'],
                {'PATH':'/home/prime/tools/bin:relative:/usr/bin'})
        self.assertEqual(result,(Path('/home/prime/tools/bin/python'),))


class CommittedDependencyTests(unittest.TestCase):
    def setUp(self):
        import hashlib,json
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        self.root=self.home/'hermes-agent';self.root.mkdir()
        key=hashlib.sha256(str(self.root).encode()).hexdigest()[:16]
        self.install=self.home/'installs'/key
        self.venv=self.install/'environments'/'generation-1'/'venv'
        self.site=self.venv/'lib/python3.14/site-packages'
        (self.site/'ruamel/yaml').mkdir(parents=True)
        (self.venv/'pyvenv.cfg').write_text('version = 3.14.9\n')
        self.python=self.venv/'bin/python';self.python.parent.mkdir()
        self.exe=self.home/'python';self.exe.write_bytes(b'fixture executable')
        self.python.symlink_to(self.exe)
        self.facts=self.install/'facts.json'
        self.facts.write_text(json.dumps({'packages':{'venv':{'environment':str(self.venv)}}}))
        self.maps='1000-2000 r-xp 00000000 00:01 123 '+str(self.site/'native.so')
        self.lease=str(self.install/'leases/environments/generation-1/lease')
    def resolve(self,maps='',handles=()):
        return q.committed_dependency(self.root,self.home,self.exe,maps,handles)
    def test_committed_tree_with_live_mapping(self):
        result=self.resolve(self.maps)
        self.assertEqual(result[:2],(self.python,self.site))
        self.assertEqual(len(result[2]),64)
    def test_committed_tree_with_live_lease(self):
        self.assertEqual(self.resolve(handles=[self.lease])[:2],(self.python,self.site))
    def test_no_live_evidence_refuses(self):
        with self.assertRaises(RuntimeError):self.resolve()
    def test_unrelated_dependency_record_refuses(self):
        import json
        self.facts.write_text(json.dumps({'packages':{'venv':{'environment':str(self.home/'other')}}}))
        with self.assertRaises(RuntimeError):self.resolve(self.maps)
    def test_foreign_python_binary_refuses(self):
        self.python.unlink();self.python.write_bytes(b'different')
        with self.assertRaises(RuntimeError):self.resolve(self.maps)
    def test_missing_committed_record_does_not_guess(self):
        self.facts.unlink()
        self.assertIsNone(self.resolve(self.maps))


if __name__=='__main__':unittest.main()
