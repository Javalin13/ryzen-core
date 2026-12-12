"""Review the actual native gate helper bodies, not live Hermes or provider calls."""
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

DIR = Path(__file__).parent / 'diagnostics' / 'r05-exact-dispatcher-stage'


def load(name):
    spec = importlib.util.spec_from_file_location(name, DIR / (name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Refusal(Exception):
    def __init__(self, reason, **kw):
        self.reason, self.fields = reason, kw


class NativeGateTests(unittest.TestCase):
    def setUp(self):
        self.auto = load('build_auto_write_gate')
        self.manual = load('build_manual_write_gate')
        self.watcher = load('build_auto_watcher')
        namespace = dict(json=json,GateRefusal=Refusal)
        exec(compile(self.auto.HELPER,'native-auto-helper','exec'),namespace)
        self.auto_gate = namespace['_ryz3n_auto_write_gate']
        namespace={}
        exec(compile(self.manual.HELPER,'native-manual-helper','exec'),namespace)
        self.manual_gate=namespace['_ryz3n_manual_fence']
        errors=types.ModuleType('persistence.core.errors');errors.AuthorityRefusal=Refusal
        parent=types.ModuleType('persistence');parent.__path__=[]
        core=types.ModuleType('persistence.core');core.__path__=[]
        p=patch.dict(sys.modules,{'persistence':parent,'persistence.core':core,
                                   'persistence.core.errors':errors})
        p.start();self.addCleanup(p.stop)
        self.authority=types.SimpleNamespace(gate_refusal=lambda:None)
        self.identity=json.dumps(['ryz3n-autowake','route','cycle'])

    def test_native_auto_gate_requires_scoped_guard(self):
        self.assertIsInstance(self.auto_gate(self.authority,self.identity,None),Refusal)
        for value in (False,None,1):
            replay=types.SimpleNamespace(ryz3n_commit_guard=lambda:value)
            self.assertEqual(self.auto_gate(self.authority,self.identity,replay).reason,'permission_denied')
        self.assertIsNone(self.auto_gate(self.authority,self.identity,types.SimpleNamespace(ryz3n_commit_guard=lambda:True)))

    def test_native_auto_guard_exception_fails_closed(self):
        def fail():raise OSError()
        self.assertEqual(self.auto_gate(self.authority,self.identity,types.SimpleNamespace(ryz3n_commit_guard=fail)).reason,'permission_denied')

    def test_native_auto_gate_preserves_other_producers_and_drain(self):
        self.assertIsNone(self.auto_gate(self.authority,json.dumps(['cron','route','id']),None))
        original=Refusal('runtime_draining')
        self.authority.gate_refusal=lambda:original
        self.assertIs(self.auto_gate(self.authority,self.identity,types.SimpleNamespace(ryz3n_commit_guard=lambda:True)),original)

    def test_manual_guard_preserves_native_fence(self):
        calls=[]
        original=lambda:calls.append('native')
        self.assertIs(self.manual_gate(original,None),original)
        self.manual_gate(original,lambda:calls.append('host') or True)()
        self.assertEqual(calls,['native','host'])
        def stopped():raise Refusal('stale_generation')
        with self.assertRaises(Refusal) as ctx:self.manual_gate(stopped,lambda:True)()
        self.assertEqual(ctx.exception.reason,'stale_generation')

    def test_manual_guard_false_or_exception_refuses(self):
        def fail():raise OSError()
        for guard in (lambda:False,fail,object()):
            with self.assertRaises(Refusal) as ctx:self.manual_gate(None,guard)()
            self.assertEqual(ctx.exception.reason,'permission_denied')

    def test_builders_refuse_unknown_installed_sources(self):
        with self.assertRaises(ValueError):self.auto.build(b'unknown')
        with self.assertRaises(ValueError):self.manual.build(b'unknown')
        with self.assertRaises(ValueError):self.watcher.build(b'unknown',b'unknown')


if __name__=='__main__':unittest.main()
