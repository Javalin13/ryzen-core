"""Existing CAL tracker: offline persistence, recovery and permission regressions."""
import concurrent.futures
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cal_tracker as cal

HERE = Path(__file__).resolve().parent
SCRIPT = HERE/"cal_tracker.py"


class CALTrackerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root/"cal_kb"

    def run_cli(self, *args, path=None):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--state",
                               str(path or self.path), *args], capture_output=True, text=True)

    def add(self, n=1, **kwargs):
        return cal.add_entry(f"failure-{n}", f"correction-{n}", f"observed-{n}",
                             state_path=self.path, **kwargs)

    def test_import_has_no_side_effect_and_root_requires_explicit_scope(self):
        env = dict(os.environ, RYZ3N_CAL_KB_PATH=str(self.root/"missing"/"state"))
        r = subprocess.run([sys.executable, "-B", "-c", "import cal_tracker"],
                           cwd=HERE, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.root/"missing").exists())
        with patch.dict(os.environ, {}, clear=True), patch.object(cal.os, "geteuid", return_value=0):
            with self.assertRaises(PermissionError):
                cal.get_all_entries()

    def test_persistence_restart_and_duplicate_identity(self):
        parent_mode = stat.S_IMODE(self.root.stat().st_mode)
        first = self.run_cli("add", "old error", "changed action", "observed outcome", "learning")
        self.assertEqual(first.returncode, 0, first.stderr)
        entry = json.loads(first.stdout)
        saved = self.run_cli("get", entry["entry_id"])
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(json.loads(saved.stdout), entry)
        duplicate = self.run_cli("add", "old error", "changed action", "observed outcome", "new text")
        self.assertEqual(json.loads(duplicate.stdout), entry)
        self.assertEqual(json.loads(self.path.read_text())["total_entries"], 1)
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), parent_mode)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.root/"cal_kb.lock").stat().st_mode), 0o600)

    def test_existing_list_and_envelope_preserve_legacy_identity(self):
        old = cal.CALEntry("old", "fix", "result").to_dict()
        old["entry_id"] = "1234567890abcdef"
        old["timestamp"] = "2026-12-10T12:00:00+00:00"
        old["lux_review_status"] = "approved"
        old["factory_inheritance_eligible"] = True
        self.path.write_text(json.dumps([old]))
        self.path.chmod(0o600)
        self.assertEqual(cal.get_entry(old["entry_id"], state_path=self.path).to_dict(), old)
        new, err = self.add()
        self.assertIsNone(err)
        self.assertIsNotNone(new)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["total_entries"], 2)
        self.assertEqual(cal.get_entry(old["entry_id"], state_path=self.path).to_dict(), old)
        self.assertIsNotNone(cal.update_entry(old["entry_id"], state_path=self.path,
                                              reusable_lesson="overwrite")[1])

    def test_corrupt_invalid_and_duplicate_state_never_overwritten(self):
        for raw in (b"{broken", b'{"entries":[]}', b'{"export_timestamp":"x","total_entries":1,"entries":[]}',
                    b'{"export_timestamp":"x","total_entries":0,"total_entries":0,"entries":[]}'):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.path.chmod(0o600)
                entry, err = self.add()
                self.assertIsNone(entry)
                self.assertTrue(err)
                self.assertEqual(self.path.read_bytes(), raw)
                self.assertNotEqual(self.run_cli("list").returncode, 0)

    def test_no_symlink_hardlink_or_unprivate_file(self):
        target = self.root/"target"
        target.write_text("unchanged")
        target.chmod(0o600)
        self.path.symlink_to(target)
        self.assertIsNone(self.add()[0])
        self.assertEqual(target.read_text(), "unchanged")
        self.path.unlink()
        os.link(target, self.path)
        self.assertIsNone(self.add()[0])
        self.path.unlink()
        self.path.write_text("[]")
        self.path.chmod(0o644)
        self.assertIsNone(self.add()[0])
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o644)
        parent = self.root/"real"
        parent.mkdir()
        alias = self.root/"alias"
        alias.symlink_to(parent, target_is_directory=True)
        entry, err = cal.add_entry("a", "b", "c", state_path=alias/"new"/"state")
        self.assertIsNone(entry)
        self.assertFalse((parent/"new").exists())
        self.root.chmod(0o777)
        try:
            self.assertIsNone(self.add()[0])
            self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o777)
        finally:
            self.root.chmod(0o700)

    def test_lock_refuses_symlink_and_linked_file(self):
        target = self.root/"target"
        target.write_text("unchanged")
        target.chmod(0o600)
        lock = self.root/"cal_kb.lock"
        lock.symlink_to(target)
        self.assertIsNone(self.add()[0])
        self.assertFalse(self.path.exists())
        self.assertEqual(target.read_text(), "unchanged")
        lock.unlink()
        os.link(target, lock)
        self.assertIsNone(self.add()[0])
        self.assertFalse(self.path.exists())

    def test_atomic_save_error_not_acknowledged_and_old_state_preserved(self):
        entry, err = self.add()
        self.assertIsNone(err)
        original = self.path.read_bytes()
        with patch.object(cal.os, "replace", side_effect=OSError("fixture disk failure")):
            new, error = self.add(2)
        self.assertIsNone(new)
        self.assertIn("failed or unconfirmed", error)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(cal.get_entry(entry.entry_id, state_path=self.path).to_dict(), entry.to_dict())
        self.assertFalse(list(self.root.glob(".cal-tmp-*")))

    def test_concurrent_process_writes_do_not_lose_records(self):
        def write(n):
            return self.run_cli("add", f"failure-{n}", f"correction-{n}", f"outcome-{n}")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(write, range(16)))
        self.assertTrue(all(r.returncode == 0 for r in results), [r.stderr for r in results])
        self.assertEqual(len(cal.get_all_entries(state_path=self.path)), 16)
        self.assertEqual(json.loads(self.path.read_text())["total_entries"], 16)

    def test_no_self_promotion_or_identity_rewrite(self):
        self.assertIsNone(self.add(factory_inheritance_eligible=True)[0])
        self.assertIsNone(self.add(lux_review_status="approved")[0])
        entry, err = self.add()
        self.assertIsNone(err)
        with self.assertRaises(TypeError):
            cal.update_entry(entry.entry_id, state_path=self.path, **{"entry_id": "bad"})
        for kwargs in ({"verified_cause": "changed"},
                       {"timestamp": "2026-01-01"}, {"lux_review_status": "approved"},
                       {"factory_inheritance_eligible": True}, {"confidence": float("nan")}):
            self.assertIsNone(cal.update_entry(entry.entry_id, state_path=self.path, **kwargs)[0])
        updated, err = cal.update_entry(entry.entry_id, state_path=self.path,
                                        reusable_lesson="verified method", confidence=0.8)
        self.assertIsNone(err)
        self.assertEqual(updated.entry_id, entry.entry_id)
        self.assertEqual(updated.timestamp, entry.timestamp)
        self.assertEqual(updated.confidence, 0.8)
        self.assertFalse(updated.factory_inheritance_eligible)

    def test_export_is_private_exclusive_and_never_overwrites_state(self):
        self.assertIsNone(self.add()[1])
        original = self.path.read_bytes()
        self.assertFalse(cal.export_cal_kb(self.path, state_path=self.path)[0])
        self.assertTrue(cal.export_cal_kb(state_path=self.path)[0])
        out = self.root/"cal_kb.export.json"
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
        exported = out.read_bytes()
        self.assertFalse(cal.export_cal_kb(state_path=self.path)[0])
        self.assertEqual(out.read_bytes(), exported)
        self.assertEqual(self.path.read_bytes(), original)

    def test_causal_claim_requires_correlation_and_is_not_verification(self):
        for n in range(3):
            self.assertIsNone(self.add(n)[1])
        self.assertFalse(cal.verify_causal_chain(state_path=self.path)[0])
        self.assertNotEqual(self.run_cli("verify").returncode, 0)
        self.assertEqual(self.run_cli("constraints").returncode, 0)

    def test_targeted_recall_across_fresh_processes(self):
        for cause, lesson in (("native supervisor environment refused", "keep exact environment boundary"),
                              ("inventory timeout", "check inventory schedule")):
            result = self.run_cli("add", cause, "bounded correction", "observed result", lesson)
            self.assertEqual(result.returncode, 0, result.stderr)
        found = self.run_cli("find", "supervisor environment")
        self.assertEqual(found.returncode, 0, found.stderr)
        matches = json.loads(found.stdout)
        self.assertEqual(len(matches), 1)
        self.assertIn("supervisor", matches[0]["verified_cause"])
        self.assertFalse(matches[0]["authority_granted"])
        self.assertEqual(matches[0]["lux_review_status"], "pending")
        entry = self.run_cli("get", matches[0]["entry_id"])
        self.assertEqual(json.loads(entry.stdout)["reusable_lesson"], "keep exact environment boundary")
        self.assertEqual(json.loads(self.run_cli("find", "unmatched-zzzz").stdout), [])

    def test_errors_fail_cli_and_remove_works(self):
        self.assertNotEqual(self.run_cli("get", "missing").returncode, 0)
        self.assertNotEqual(self.run_cli("add", "a", "b").returncode, 0)
        self.assertNotEqual(self.run_cli("add", "a", "b", "c", "rule", "pending", "true").returncode, 0)
        entry, _ = self.add()
        self.assertEqual(self.run_cli("remove", entry.entry_id).returncode, 0)
        self.assertFalse(cal.get_all_entries(state_path=self.path))


if __name__ == "__main__":
    unittest.main()
