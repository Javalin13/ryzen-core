"""Actual marker helper on temporary files; simulated native telemetry and service identity."""
from datetime import datetime,timezone,timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).parent/'diagnostics'/'r05-exact-dispatcher-stage'/'rehearse_native_drain.py'
spec=importlib.util.spec_from_file_location('r05_native_drain',SOURCE)
d=importlib.util.module_from_spec(spec);sys.modules[spec.name]=d;spec.loader.exec_module(d)


class MarkerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'.drain_request.json'
        self.helper=d.MARKER_HELPER.replace('/home/prime/.hermes/.drain_request.json',str(self.path))
        self.raw=d.marker_bytes(datetime.now(timezone.utc),'boot:1','fixture')
    def invoke(self,action,raw=None,digest=None):
        cmd=[sys.executable,'-I','-B','-c',self.helper,action]
        if digest is not None:cmd.append(digest)
        return subprocess.run(cmd,input=raw,capture_output=True,timeout=10)
    def test_exact_create_and_remove(self):
        self.assertEqual(self.invoke('create',self.raw).returncode,0)
        self.assertEqual(self.path.read_bytes(),self.raw)
        self.assertEqual(json.loads(self.raw)['action'],'drain')
        self.assertEqual(self.invoke('remove',digest=hashlib.sha256(self.raw).hexdigest()).returncode,0)
        self.assertFalse(self.path.exists())
    def test_foreign_marker_never_overwritten_or_removed(self):
        self.path.write_bytes(b'foreign')
        self.assertNotEqual(self.invoke('create',self.raw).returncode,0)
        self.assertNotEqual(self.invoke('remove',digest=hashlib.sha256(self.raw).hexdigest()).returncode,0)
        self.assertEqual(self.path.read_bytes(),b'foreign')
    def test_symlink_not_followed(self):
        other=self.path.parent/'other';other.write_bytes(self.raw);self.path.symlink_to(other)
        self.assertNotEqual(self.invoke('create',self.raw).returncode,0)
        self.assertNotEqual(self.invoke('remove',digest=hashlib.sha256(self.raw).hexdigest()).returncode,0)
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(other.read_bytes(),self.raw)


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc);self.t=0
        self.raw=b'owned';self.connected=True
        self.state='draining';self.work=0;self.stale=False
        self.drain=d.NativeDrain(self.status,lambda:True,clock=lambda:self.t,sleep=self.sleep)
        self.drain.raw=self.raw
        p=patch.object(d,'read_marker',return_value=self.raw);p.start();self.addCleanup(p.stop)
        p=patch.object(d.os.path,'lexists',return_value=False);p.start();self.addCleanup(p.stop)
    def sleep(self,n):self.t+=n
    def status(self):
        return {'state':self.state,'telegram_connected':self.connected,'active_work_count':self.work},self.now+timedelta(seconds=0 if self.stale else self.t)
    def test_two_distinct_idle_samples(self):
        self.assertTrue(self.drain.wait('draining',timeout=5,idle=True,owned=True,after=self.now))
        self.assertEqual(self.t,2)
    def test_busy_or_disconnected_or_stale_never_pass(self):
        for attr,value,default in [('work',1,0),('connected',False,True),('stale',True,False)]:
            self.t=0;setattr(self,attr,value)
            self.assertFalse(self.drain.wait('draining',timeout=4,idle=True,owned=True,after=self.now))
            setattr(self,attr,default)
    def test_peer_identity_change_refused(self):
        self.drain.identity=lambda:False
        with self.assertRaises(RuntimeError):self.drain.wait('draining',timeout=2,owned=True)
    def test_marker_change_refused(self):
        with patch.object(d,'read_marker',return_value=b'foreign'):
            with self.assertRaises(RuntimeError):self.drain.wait('draining',timeout=2,owned=True)
    def test_release_requires_fresh_running_and_absent_marker(self):
        self.state='running'
        self.assertTrue(self.drain.wait('running',timeout=3,after=self.now,samples=1))
        with patch.object(d.os.path,'lexists',return_value=True):
            with self.assertRaises(RuntimeError):self.drain.wait('running',timeout=3,samples=1)
    def test_failed_wait_always_clears_owned_marker(self):
        self.state='running'
        with patch.object(self.drain,'begin'),patch.object(self.drain,'wait',return_value=False),patch.object(self.drain,'clear') as clear:
            with self.assertRaises(RuntimeError):d.rehearse(self.drain)
            clear.assert_called_once()


if __name__=='__main__':unittest.main()
