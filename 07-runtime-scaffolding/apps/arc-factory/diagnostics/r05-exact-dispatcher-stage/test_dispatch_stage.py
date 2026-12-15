"""Offline exact-input review; run with installed dispatcher path as argument.
No live checkout, provider, receipt publication or service modifications.
"""
import hashlib
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

SOURCE_SHA = 'ba62cead2f17f152465822eaa096fb3259183029615a3fe7df4e056995d96777'
PATCHED_SHA = '33c9494deb83cb14c8f6bb6b8dc274051c19c3732ffad8464449dc1c1d5b2424'
PATCH = pathlib.Path(__file__).with_name('dispatch_freshness.stage.patch')
SOURCE = pathlib.Path(sys.argv.pop(1)).resolve()


def run_git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], stderr=subprocess.PIPE).decode().strip()


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class StageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        raw = SOURCE.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), SOURCE_SHA)
        original = self.root / 'original.py'
        original.write_bytes(raw)
        candidate = self.root / 'dispatch_freshness.py'
        candidate.write_bytes(raw)
        run_git(self.root, 'init', '-q')
        run_git(self.root, 'apply', '--check', str(PATCH))
        run_git(self.root, 'apply', str(PATCH))
        self.assertEqual(hashlib.sha256(candidate.read_bytes()).hexdigest(), PATCHED_SHA)
        compile(candidate.read_bytes(), str(candidate), 'exec')
        # Stub host boundary imports; Git worktree operations below are real.
        guard = types.ModuleType('master_alignment_guard')
        guard.capture = guard._git = guard._head = lambda *a: None
        wl = types.ModuleType('worklist_context')
        wl.worklist_context = lambda base, work: 'WORKLIST ' + base
        ctx = types.ModuleType('mission_context_integration')
        ctx.select_publication_mode = lambda blob: 'agent_published'
        ctx.publisher_instruction = lambda cycle, base, work, **kw: 'PUBLISH ' + cycle + ' ' + base
        modules = patch.dict(sys.modules, {'master_alignment_guard': guard, 'worklist_context': wl,
                                           'mission_context_integration': ctx})
        modules.start(); self.addCleanup(modules.stop)
        self.old = load('stage_original', original)
        self.new = load('stage_candidate', candidate)
        self.repo = self.root / 'repo'; self.repo.mkdir()
        run_git(self.repo, 'init', '-q')
        self.raw = '# CURRENT — RYZ3N operational bridge\nScope: existing nonprivileged operational authority\n\nWork.\n# HISTORY — superseded and pending historical directives\nOld.'
        (self.repo / 'TO_PRIME.md').write_text(self.raw, encoding='utf-8')
        run_git(self.repo, 'add', 'TO_PRIME.md')
        run_git(self.repo, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
        self.base = run_git(self.repo, 'rev-parse', 'HEAD')
        self.blob = run_git(self.repo, 'rev-parse', 'HEAD:TO_PRIME.md')
        self.cycle = 'mission-' + 'a'*32
        self.snap = types.SimpleNamespace(head=self.base, blobs={'TO_PRIME.md': self.blob})
        self.mission = types.SimpleNamespace(base=self.base, blob=self.blob, cycle=self.cycle,
            digest=hashlib.sha256(self.new.active_task(self.raw).encode()).hexdigest())
        for mod in (self.old, self.new):
            mod.REPO = str(self.repo)
            mod.snapshot = lambda: (self.snap, self.raw)
            mod._head = lambda repo: run_git(repo, 'rev-parse', 'HEAD')

    def stage(self, **kw):
        # Worktrees remain only in the temporary test directory.
        with patch.object(self.new.tempfile, 'mkdtemp', return_value=str(self.root/'scratch')):
            return self.new.stage_pinned(self.mission, approved_blob=self.blob, **kw)

    def test_existing_receipt_contract(self):
        # selftest patches snapshot and Git itself, as it did on the installed host.
        self.new.selftest()

    def test_parser_bytes_exact(self):
        self.assertEqual(self.new.active_task_bytes(self.raw.encode()), self.old.active_task(self.raw))
        with self.assertRaises(TypeError): self.new.active_task_bytes(self.raw)
        with self.assertRaises(UnicodeDecodeError): self.new.active_task_bytes(b'\xff')

    def test_manual_prompt_unchanged(self):
        scratch = self.root/'scratch'
        with patch.object(self.old.tempfile, 'mkdtemp', return_value=str(scratch)), patch.object(self.old.uuid, 'uuid4', return_value=types.SimpleNamespace(hex='a'*32)), patch.object(sys, 'argv', ['dispatcher', '--prompt']), redirect_stdout(StringIO()) as out:
            self.old.main()
        expected = out.getvalue()
        run_git(self.repo, 'worktree', 'remove', str(scratch/'checkout'))
        with patch.object(self.new.tempfile, 'mkdtemp', return_value=str(scratch)), patch.object(self.new.uuid, 'uuid4', return_value=types.SimpleNamespace(hex='a'*32)), patch.object(sys, 'argv', ['dispatcher', '--prompt']), redirect_stdout(StringIO()) as out:
            self.new.main()
        self.assertEqual(out.getvalue(), expected)

    def test_pinned_automatic_real_worktree(self):
        prompt = self.stage(automatic=True)
        self.assertTrue(prompt.startswith('Reviewed AutoBridge wake. '+self.cycle+' '+self.base))
        self.assertIn('PUBLISH '+self.cycle+' '+self.base, prompt)
        self.assertNotIn('Founder authenticated Consume.', prompt)
        self.assertEqual(run_git(self.root/'scratch'/'checkout', 'rev-parse', 'HEAD'), self.base)
        self.assertEqual(run_git(self.root/'scratch'/'checkout', 'status', '--porcelain'), '')

    def test_denial_precedes_worktree(self):
        with self.assertRaises(PermissionError): self.new.stage_pinned(self.mission, approved_blob='f'*40)
        self.mission.digest = '0'*64
        with self.assertRaises(ValueError): self.stage()
        self.mission.base = 'f'*40
        with self.assertRaises(ValueError): self.stage()
        self.assertFalse((self.root/'scratch').exists())

    def test_remote_movement_rejected(self):
        self.new._head = lambda repo: 'f'*40
        with self.assertRaises(ValueError): self.stage()
        self.assertFalse((self.root/'scratch').exists())


if __name__ == '__main__': unittest.main()
