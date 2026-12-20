"""Offline checks for the cutover's DB helper and narrow activator scope.
No actual service, root path, or production database operations occur.
"""
import os
import stat
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import install_m01_disabled as m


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
            db.chmod(0o600)
            ctrl=root/"ctrl";ctrl.mkdir()
            # Copy the actual candidate, only substitute fixture home/control
            # paths in the manual host module for this isolated test.
            here=pathlib.Path(__file__).resolve().parent
            source=here.parent/"m01-offline"
            if not source.is_dir():source=here
            for name in ("autobridge_manual_host.py","autobridge_native_ingress.py",
                         "autobridge_wake.py","master_alignment_guard.py","mission_publication_gate.py"):
                shutil.copyfile(source/name,ctrl/name)
            man=ctrl/"autobridge_manual_host.py"
            man.write_text(man.read_text().replace("/home/prime/.hermes",str(home)).replace("/opt/ryz3n-prime-control",str(ctrl)))
            helper=m.DB_HELPER.replace("/home/prime/.hermes/ryz3n-autobridge/master-claims.sqlite3",str(db)).replace("/opt/ryz3n-prime-control",str(ctrl))
            def run(mode,fp=""):
                return subprocess.run([sys.executable,"-I","-B","-c",helper,mode,fp,m.RECEIPT],capture_output=True,check=True)
            fingerprint,raw=run("snapshot").stdout.split(b"\n",1)
            self.assertTrue(raw.startswith(b"SQLite format 3\0"))
            self.assertEqual(run("migrate",fingerprint.decode()).stdout.strip(),fingerprint)
            self.assertEqual(run("verify",fingerprint.decode()).stdout.strip(),fingerprint)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM wake_qualification").fetchone(),(0,))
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
