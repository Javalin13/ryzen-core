"""Exercise deployment and rollback only in temporary test directories."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'/'deployment_transaction.py'
spec=importlib.util.spec_from_file_location('r05_deployment_transaction',SOURCE)
tx=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=tx
spec.loader.exec_module(tx)


class TransactionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.target=self.root/'target'
        self.target.mkdir()
        self.candidates=self.root/'candidates'
        self.candidates.mkdir()
        self.journal=self.root/'journal'
        self.original=b'x = 1\n'
        self.revised=b'x = 2\n'
        self.new=b'y = 3\n'
        self.a=self.target/'a.py'
        self.b=self.target/'b.py'
        self.a.write_bytes(self.original)
        self.a.chmod(0o640)
        (self.candidates/'a.py').write_bytes(self.revised)
        (self.candidates/'b.py').write_bytes(self.new)
        self.entries=[
            tx.Replacement('a',self.a,self.candidates/'a.py',tx.fingerprint(self.original,'git'),tx.fingerprint(self.revised,'sha256')),
            tx.Replacement('b',self.b,self.candidates/'b.py',None,tx.fingerprint(self.new,'sha256'))]

    def prepare(self):
        tx.prepare(self.entries,self.journal)

    def test_roundtrip_preserves_bytes_modes_and_absence(self):
        self.prepare()
        self.assertEqual(tx.inspect(self.journal),(('a','old'),('b','old')))
        self.assertEqual(tx.apply(self.journal),(('a','new'),('b','new')))
        self.assertEqual(self.a.read_bytes(),self.revised)
        self.assertEqual(self.a.stat().st_mode & 0o777,0o640)
        self.assertEqual(self.b.read_bytes(),self.new)
        self.assertEqual(tx.rollback(self.journal),(('a','old'),('b','old')))
        self.assertEqual(self.a.read_bytes(),self.original)
        self.assertEqual(self.a.stat().st_mode & 0o777,0o640)
        self.assertFalse(self.b.exists())
        self.assertEqual(tx.rollback(self.journal),(('a','old'),('b','old')))

    def test_interruption_preserves_backups_and_requires_rollback(self):
        self.prepare()
        real=tx._replace
        def fail_second(p,raw,meta):
            if p==self.b:raise OSError('fixture interruption')
            return real(p,raw,meta)
        with patch.object(tx,'_replace',side_effect=fail_second):
            with self.assertRaises(OSError):tx.apply(self.journal)
        self.assertEqual(tx.inspect(self.journal),(('a','new'),('b','old')))
        with self.assertRaises(ValueError):tx.apply(self.journal)
        self.assertEqual(tx.rollback(self.journal),(('a','old'),('b','old')))

    def test_interrupted_rollback_is_idempotent(self):
        self.prepare()
        tx.apply(self.journal)
        real=tx._replace
        def fail_last(p,raw,meta):
            if p==self.a:raise OSError('fixture interruption')
            return real(p,raw,meta)
        with patch.object(tx,'_replace',side_effect=fail_last):
            with self.assertRaises(OSError):tx.rollback(self.journal)
        self.assertEqual(tx.inspect(self.journal),(('a','new'),('b','old')))
        self.assertEqual(tx.rollback(self.journal),(('a','old'),('b','old')))

    def test_rollback_refuses_unknown_drift_before_any_changes(self):
        self.prepare()
        tx.apply(self.journal)
        self.a.write_bytes(b'unknown = True\n')
        with self.assertRaises(ValueError):tx.rollback(self.journal)
        self.assertEqual(self.b.read_bytes(),self.new)
        self.assertEqual(self.a.read_bytes(),b'unknown = True\n')

    def test_candidate_changed_before_prepare_refuses(self):
        (self.candidates/'b.py').write_bytes(b'other = True\n')
        with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.journal.exists())
        self.assertFalse(self.b.exists())

    def test_original_changed_before_prepare_refuses(self):
        self.a.write_bytes(b'other = True\n')
        with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.journal.exists())

    def test_unexpected_existing_new_file_refuses(self):
        self.b.write_bytes(self.new)
        with self.assertRaises(ValueError):self.prepare()
        self.assertFalse(self.journal.exists())

    def test_tampered_backup_refuses_before_writing(self):
        self.prepare()
        (self.journal/'0.old').write_bytes(b'broken\n')
        with self.assertRaises(ValueError):tx.apply(self.journal)
        self.assertEqual(self.a.read_bytes(),self.original)
        self.assertFalse(self.b.exists())

    def test_unknown_drift_after_prepare_refuses(self):
        self.prepare()
        self.a.write_bytes(b'changed = 1\n')
        with self.assertRaises(ValueError):tx.apply(self.journal)
        self.assertFalse(self.b.exists())

    def test_symlink_target_refused(self):
        self.b.symlink_to(self.a)
        with self.assertRaises(ValueError):self.prepare()
        self.assertTrue(self.b.is_symlink())

    def test_unknown_metadata_refused(self):
        self.prepare()
        tx.apply(self.journal)
        self.b.chmod(0o600)
        with self.assertRaises(ValueError):tx.rollback(self.journal)
        self.assertEqual(self.a.read_bytes(),self.revised)

    def test_incomplete_journal_never_applies(self):
        self.journal.mkdir(mode=0o700)
        with self.assertRaises(ValueError):tx.apply(self.journal)
        self.assertEqual(self.a.read_bytes(),self.original)

    def test_guard_refusal_between_replacements_preserves_recoverable_state(self):
        self.prepare()
        checks=iter((True,False))
        with self.assertRaises(RuntimeError):tx.apply(self.journal,guard=lambda:next(checks))
        self.assertEqual(tx.inspect(self.journal),(('a','new'),('b','old')))
        self.assertEqual(tx.rollback(self.journal,guard=lambda:True),(('a','old'),('b','old')))

    def test_guard_refusal_during_rollback_preserves_candidate(self):
        self.prepare()
        tx.apply(self.journal)
        with self.assertRaises(RuntimeError):tx.rollback(self.journal,guard=lambda:False)
        self.assertEqual(tx.inspect(self.journal),(('a','new'),('b','new')))

    def test_noop_replacement_refused(self):
        (self.candidates/'a.py').write_bytes(self.original)
        self.entries[0]=tx.Replacement('a',self.a,self.candidates/'a.py',
            tx.fingerprint(self.original,'git'),tx.fingerprint(self.original,'sha256'))
        with self.assertRaises(ValueError):self.prepare()


if __name__=='__main__':unittest.main()
