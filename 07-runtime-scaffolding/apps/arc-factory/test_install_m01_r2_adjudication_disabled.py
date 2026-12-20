"""Offline checks for the cutover's DB helper and narrow activator scope.
No actual service, root path, or production database operations occur.
"""
import os
import hashlib
import stat
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import install_m01_r2_adjudication_disabled as m


class CutoverTests(unittest.TestCase):
    def test_database_snapshot_migration_and_wrong_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);home=root/"home";home.mkdir(mode=0o700)
            state=home/"ryz3n-autobridge";state.mkdir(mode=0o700)
            db=state/"master-claims.sqlite3"
            with sqlite3.connect(db) as c:
                c.execute("CREATE TABLE wake_claims (digest TEXT PRIMARY KEY, admitted_commit TEXT NOT NULL, admitted_blob TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT UNIQUE)")
                c.execute("CREATE TABLE wake_missions (digest TEXT PRIMARY KEY, cycle TEXT NOT NULL UNIQUE)")
                c.execute("INSERT INTO wake_claims VALUES (?,?,?,?,?)",("a"*64,"b"*40,"c"*40,"receipted",m.RECEIPT))
                c.execute("INSERT INTO wake_missions VALUES (?,?)",("a"*64,"mission-"+"d"*32))
                c.execute("CREATE TABLE wake_qualification (singleton INTEGER PRIMARY KEY, plan_id TEXT, state TEXT, reason TEXT)")
                c.execute("CREATE TABLE wake_qualification_slots (ordinal INTEGER PRIMARY KEY,digest TEXT,disposition TEXT,current_instruction INTEGER,decision TEXT)")
                c.execute("INSERT INTO wake_qualification VALUES (1,?,'failed','non_green_or_historical_receipt')",(m.PREDECESSOR,))
                digest='7eb331f1fa6f9cfe19f364753c75663769cb263a11ad28204b72f66902a5c732'
                c.execute("INSERT INTO wake_qualification_slots VALUES (0,?,'AMBER',1,NULL)",(digest,))
                c.execute("INSERT INTO wake_claims VALUES (?,?,?,?,?)",(digest,'15a36bfb610be535585ea079423da027336360da','65663d97692dceb652e1a0e5f5b2626525bbe248','receipted',m.AMBER_RECEIPT))
                c.execute("INSERT INTO wake_missions VALUES (?,?)",(digest,'mission-b7a395a4957d43c3b2f0e5fc4db58dcc'))
                c.execute("CREATE TABLE wake_qualification_r2 (singleton INTEGER PRIMARY KEY, plan_id TEXT, state TEXT, reason TEXT)")
                c.execute("CREATE TABLE wake_qualification_slots_r2 (ordinal INTEGER PRIMARY KEY,digest TEXT,disposition TEXT,current_instruction INTEGER,decision TEXT)")
                c.execute("INSERT INTO wake_qualification_r2 VALUES (1,'9481290042f86a354d0096a4d0d8b0bfb89ee0c1478714038e400a73870da7de','failed','non_green_or_historical_receipt')")
                digest='0951d61a7c08ee9c47b5ea730f19d1fa48913536884fa77dd9ed11d21c16b272'
                c.execute("INSERT INTO wake_qualification_slots_r2 VALUES (0,?,'AMBER',1,NULL)",(digest,))
                c.execute("INSERT INTO wake_claims VALUES (?,?,?,?,?)",(digest,'2d28935ff7ee1eac35a331b8099559d0620c9ba0','739caeacc6ff0b3abcacc5a680a0c7bd470ce088','receipted','e1d31e0902dc215aa83da6f4e373786154c9a7d3'))
                c.execute("INSERT INTO wake_missions VALUES (?,?)",(digest,'mission-8e256d00f92f4b039e1126d168b2b47c'))
            db.chmod(0o600)
            ctrl=root/"ctrl";ctrl.mkdir()
            # Copy the actual candidate, only substitute fixture home/control
            # paths in the manual host module for this isolated test.
            here=pathlib.Path(__file__).resolve().parent
            source=here
            for name in ("autobridge_manual_host.py","autobridge_native_ingress.py",
                         "autobridge_wake.py","master_alignment_guard.py","mission_publication_gate.py"):
                shutil.copyfile(source/name,ctrl/name)
            man=ctrl/"autobridge_manual_host.py"
            man.write_text(man.read_text().replace("/home/prime/.hermes",str(home)).replace("/opt/ryz3n-prime-control",str(ctrl)))
            helper=m.DB_HELPER.replace("/home/prime/.hermes/ryz3n-autobridge/master-claims.sqlite3",str(db)).replace("/opt/ryz3n-prime-control",str(ctrl))
            def run(mode,fp=""):
                return subprocess.run([sys.executable,"-I","-B","-c",helper,mode,fp,m.RECEIPT,m.PREDECESSOR,m.AMBER_RECEIPT],capture_output=True,check=True)
            fingerprint,raw=run("snapshot").stdout.split(b"\n",1)
            self.assertTrue(raw.startswith(b"SQLite format 3\0"))
            self.assertEqual(run("migrate",fingerprint.decode()).stdout.strip(),fingerprint)
            self.assertEqual(run("verify",fingerprint.decode()).stdout.strip(),fingerprint)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM wake_qualification").fetchone(),(1,))
                self.assertEqual(c.execute("SELECT COUNT(*) FROM wake_qualification_r2").fetchone(),(1,))
                self.assertEqual(c.execute("SELECT COUNT(*) FROM wake_qualification_slots_r2").fetchone(),(1,))
                self.assertEqual(c.execute("SELECT COUNT(*) FROM wake_r2_resolution").fetchone(),(0,))
            with self.assertRaises(subprocess.CalledProcessError):run("verify","0"*64)

    def test_source_overlay_traversable_and_private_umask_restored(self):
        original=os.umask(0o077)
        try:
            with tempfile.TemporaryDirectory() as d:
                root=pathlib.Path(d)
                with self.assertRaisesRegex(RuntimeError,"probe refusal"):
                    with m.readable_source_overlay():
                        for name in ("control","native"):
                            path=root/name
                            path.mkdir(mode=0o755)
                            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o755)
                            file=path/"candidate.py"
                            file.write_text("pass\n");file.chmod(0o444)
                            self.assertEqual(stat.S_IMODE(file.stat().st_mode),0o444)
                        home=root/"home";home.mkdir(mode=0o700)
                        self.assertEqual(stat.S_IMODE(home.stat().st_mode),0o700)
                        raise RuntimeError("probe refusal")
                private=root/"journal";private.mkdir(mode=0o755)
                self.assertEqual(stat.S_IMODE(private.stat().st_mode),0o700)
        finally:
            os.umask(original)

    def test_overlay_blocks_live_control_import_and_checks_candidate_hash(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            gateway=root/"gateway";gateway.mkdir()
            (gateway/"__init__.py").write_text("")
            ctrl=root/"ctrl";ctrl.mkdir()
            native=root/"native";native.mkdir()
            live=root/"live";live.mkdir()
            (live/"autobridge_native_ingress.py").write_text("raise RuntimeError('LIVE MODULE LEAK')\n")
            for name in ("run_inbound","run_goals"):
                (native/(name+".py")).write_text("")
            (native/"session_authority.py").write_text("def _ryz3n_manual_fence(): pass\n")
            (native/"session_automation.py").write_text("def _ryz3n_auto_write_gate(): pass\n")
            dispatch=ctrl/"dispatch_freshness.py"
            dispatch.write_text("import sys\nsys.path.insert(0,"+repr(str(live))+")\nimport autobridge_native_ingress\ndef stage_pinned(): pass\n")
            (ctrl/"autobridge_manual_host.py").write_text("def manual_consume(): pass\n")
            (ctrl/"autobridge_auto_host.py").write_text("def schedule_tick(): pass\n")
            for name in ("autobridge_native_ingress","autobridge_hermes_route",
                         "autobridge_wake","mission_publication_gate","master_alignment_guard",
                         "worklist_context","mission_context_integration","mission_context"):
                (ctrl/(name+".py")).write_text("# exact overlay fixture\n")
            hashes={name:hashlib.sha256((ctrl/name).read_bytes()).hexdigest() for name in m.PAIRS}
            def run():
                return subprocess.run([sys.executable,"-I","-B","-c",
                    m.overlay_probe_code(hashes),str(root),str(ctrl),str(native),
                    str(pathlib.Path(sys.prefix).resolve())],capture_output=True,text=True)
            result=run()
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn("R05_IMPORT_OK: 11 exact candidate module origins",result.stdout)
            # An explicitly preloaded module from the live root must still
            # fail, rather than being silently evicted/reimported.
            (live/"autobridge_native_ingress.py").write_text("pass\n")
            dispatch.write_text("import importlib.util,sys\nspec=importlib.util.spec_from_file_location('autobridge_native_ingress',"+
                repr(str(live/"autobridge_native_ingress.py"))+")\nm=importlib.util.module_from_spec(spec)\nsys.modules[spec.name]=m\nspec.loader.exec_module(m)\ndef stage_pinned(): pass\n")
            result=run()
            self.assertNotEqual(result.returncode,0)
            self.assertIn("AssertionError: autobridge_native_ingress",result.stderr)
            (ctrl/"autobridge_native_ingress.py").write_text("# changed source\n")
            result=run()
            self.assertNotEqual(result.returncode,0)
            self.assertIn("AssertionError: autobridge_native_ingress.py",result.stderr)

    def test_activator_scope_and_dependency_refusals(self):
        unit="pk-debconf-helper.socket";target="pk-debconf-helper.service"
        fields={"Id":unit,"LoadState":"loaded","ActiveState":"active","SubState":"listening",
                "FragmentPath":"/usr/lib/systemd/user/"+unit,"DropInPaths":"","Triggers":target,
                "RequiredBy":target,"BoundBy":"","ConsistsOf":"","PropagatesStopTo":""}
        class Prep:
            def __init__(self,status,dep):self.status=status;self.dep=dep
            def show(self,command,unit,fields):return self.status if unit.endswith(".socket") else self.dep
        class Service:command=[]
        idle={"Id":target,"ActiveState":"inactive","SubState":"dead"}
        with patch.object(m,"trusted"):
            self.assertTrue(m.activator_status(Prep(fields,idle),Service(),unit,target))
            for change in ({"RequiredBy":"hermes-gateway.service"},{"DropInPaths":"/tmp/config"},
                           {"Triggers":"unknown.service"},{"SubState":"running"}):
                with self.subTest(change=change),self.assertRaises(RuntimeError):
                    m.activator_status(Prep(dict(fields,**change),idle),Service(),unit,target)
            with self.assertRaises(RuntimeError):
                m.activator_status(Prep(fields,dict(idle,ActiveState="active",SubState="running")),Service(),unit,target)

if __name__=="__main__":unittest.main()
