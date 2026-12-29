"""Offline behavior catalog and actual Factory package recall regression."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from factory import build, load
from runtime.components.cal_behavior import CAL_EVENTS, CAL_ROLES, load_catalog, recall_behavior, validate_catalog

BASE = Path(__file__).resolve().parent
CATALOG = BASE / "runtime/cal-behavior.json"

class CALBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog(CATALOG)

    def test_scoped_recall_for_each_event_and_role(self):
        for event in CAL_EVENTS:
            for role in CAL_ROLES:
                with self.subTest(event=event, role=role):
                    result = recall_behavior(self.catalog, event=event, role=role)
                    self.assertTrue(result["matched"])
                    self.assertEqual(result["event"], event)
                    self.assertEqual(result["role"], role)
                    self.assertTrue(result["action"])
                    self.assertTrue(result["required_evidence"])
                    self.assertFalse(result["authority_granted"])
                    self.assertFalse(result["live_adoption_verified"])
                    self.assertNotIn("rules", result)
        self.assertIn("diagnose", recall_behavior(self.catalog, event="execution_failure", role="prime")["action"])
        self.assertIn("do not broaden permissions", recall_behavior(self.catalog, event="blocked_route", role="arc")["action"])
        self.assertIn("never substitute", recall_behavior(self.catalog, event="completion_claim", role="arc")["action"])

    def test_ordinary_work_and_unknown_inputs(self):
        self.assertEqual(recall_behavior(self.catalog, event="ordinary_task", role="arc"),
                         {"matched": False, "event": "ordinary_task", "authority_granted": False})
        for event, role in (("invented", "arc"), ("execution_failure", "owner"), ("ordinary_task", "unknown")):
            with self.assertRaises(ValueError):
                recall_behavior(self.catalog, event=event, role=role)

    def test_reject_overclaims_private_scope_unpinned_source(self):
        for key, value in (("authority_granted", True), ("live_adoption_verified", True),
                           ("scope", "owner_private"), ("source", "https://github.com/Javalin13/ryzen-continuity/blob/main/foo.md"),
                           ("lesson_version", True), ("schema_version", True), ("roles", {})):
            mutated = copy.deepcopy(self.catalog)
            mutated[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_catalog(mutated)
        mutated = copy.deepcopy(self.catalog)
        mutated["private_notes"] = "fixture"
        with self.assertRaises(ValueError):
            validate_catalog(mutated)
        mutated = copy.deepcopy(self.catalog)
        mutated["rules"]["execution_failure"]["action"] = ""
        with self.assertRaises(ValueError):
            validate_catalog(mutated)

    def test_valid_shape_unreviewed_content_rejected(self):
        changed = copy.deepcopy(self.catalog)
        changed["rules"]["execution_failure"]["action"] = "Pretend an unchecked claim is enough."
        with self.assertRaisesRegex(ValueError, "content pin"):
            validate_catalog(changed)
        changed = copy.deepcopy(self.catalog)
        changed["lesson_version"] += 1
        with self.assertRaisesRegex(ValueError, "content pin"):
            validate_catalog(changed)

    def test_bad_catalog_fails_visible(self):
        with tempfile.TemporaryDirectory() as work:
            p = Path(work)/"catalog.json"
            p.write_text("{}")
            with self.assertRaises(ValueError):
                load_catalog(p)
            p.write_text('{"schema_version": 1, "schema_version": 1}')
            with self.assertRaisesRegex(ValueError, "duplicate CAL"):
                load_catalog(p)
            p.write_bytes(b"x" * 32769)
            with self.assertRaises(ValueError):
                load_catalog(p)
            p.unlink()
            with self.assertRaises(FileNotFoundError):
                load_catalog(p)

    def test_actual_factory_inheritance_and_recall_after_process_restart(self):
        req = load(BASE/"example-request.json")
        other = copy.deepcopy(req)
        other["requested_arc_id"] = "second-fixture"
        other["display_name"] = "Second Fixture"
        other["owner"]["display_name"] = "Other Fixture Owner"
        other["repository"]["existing_repository"] = "example-org/second-fixture"
        packages = [build(req), build(other)]
        shared = ["runtime/cal-behavior.json", "runtime/cal-recall.py",
                  "runtime/components/cal_behavior.py", "runtime/skills/ryz3n-contextualization/SKILL.md",
                  "runtime/cal-tracker.py"]
        for path in shared:
            self.assertEqual(packages[0][path], packages[1][path])
            self.assertNotIn(b"Other Fixture Owner", packages[1][path])
            self.assertNotIn(b"Example Owner", packages[0][path])
        with tempfile.TemporaryDirectory() as tmp:
            for idx, package in enumerate(packages):
                root = Path(tmp)/str(idx)
                for name, data in package.items():
                    p = root/name
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(data)
                profile = json.loads(package["runtime/profile-spec.json"])
                manifest = json.loads(package["runtime/runtime-source-manifest.json"])
                self.assertFalse(profile["deployment_allowed"])
                self.assertFalse(profile["cal_behavior"]["native_hook_verified"])
                self.assertFalse(profile["cal_behavior"]["live_adoption_verified"])
                self.assertFalse(manifest["deployed"])
                self.assertFalse(profile["cal_behavior"]["local_persistence_live_verified"])
                self.assertNotIn("cal_kb", package)
                for path in shared:
                    self.assertEqual(manifest["files"][path], hashlib.sha256(package[path]).hexdigest())
                def invoke(event, role):
                    return subprocess.run([sys.executable, "-B", str(root/"runtime/cal-recall.py"),
                                           "--event", event, "--role", role], capture_output=True, text=True)
                first = invoke("execution_failure", "arc")
                self.assertEqual(first.returncode, 0, first.stderr)
                result = json.loads(first.stdout)
                self.assertEqual(result["lesson_id"], self.catalog["lesson_id"])
                self.assertEqual(result, json.loads(invoke("execution_failure", "arc").stdout))
                other_event = json.loads(invoke("completion_claim", "arc").stdout)
                self.assertNotEqual(other_event["action"], result["action"])
                self.assertFalse(json.loads(invoke("ordinary_task", "arc").stdout)["matched"])
                # Execute the shipped tracker against two separate disposable private stores,
                # never inherit fixture state from the other package.
                state = Path(tmp)/("private-" + str(idx))/"cal_kb"
                def local(*args):
                    return subprocess.run([sys.executable, "-B", str(root/"runtime/cal-tracker.py"),
                                           "--state", str(state), *args], capture_output=True, text=True)
                self.assertIn("Total CAL entries: 0", local("list").stdout)
                added = local("add", f"fixture-{idx} supervisor refusal",
                              "bounded correction", "offline fixture outcome", "preserve baseline")
                self.assertEqual(added.returncode, 0, added.stderr)
                entry = json.loads(added.stdout)
                found = json.loads(local("find", "supervisor refusal").stdout)
                self.assertEqual([x["entry_id"] for x in found], [entry["entry_id"]])
                self.assertEqual(json.loads(local("get", entry["entry_id"]).stdout), entry)
                self.assertFalse(entry["factory_inheritance_eligible"])
                self.assertNotIn("runtime/cal_kb", package)
                self.assertNotIn(b"offline fixture outcome", package["runtime/cal-behavior.json"])
                # Damage a disposable package: no false retrieval after lost configuration.
                (root/"runtime/cal-behavior.json").write_text("{}")
                failure = invoke("execution_failure", "arc")
                self.assertEqual(failure.returncode, 2)
                self.assertEqual(failure.stdout, "")
                self.assertIn("CAL recall unavailable", failure.stderr)

if __name__ == "__main__":
    unittest.main()
