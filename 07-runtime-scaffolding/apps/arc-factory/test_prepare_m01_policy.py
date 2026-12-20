"""Offline selector checks, no live state or wake policy interaction."""
import json
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import prepare_m01_policy as policy


class BindingTest(unittest.TestCase):
    def test_exact_route_and_refusals(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);founder=root/"founder"
            founder.write_text("test-founder");founder.chmod(0o600)
            db=root/"state.db"
            with sqlite3.connect(db) as c:
                c.executescript("CREATE TABLE runtime_epoch(singleton,epoch,instance_id); INSERT INTO runtime_epoch VALUES(1,7,'instance'); CREATE TABLE sessions(id,session_key,parent_session_id,user_id,chat_id,source,chat_type,thread_id,ended_at,archived); CREATE TABLE session_admissions(target_session_id,payload_json);")
                c.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?,?,?)",("tip","route",None,"test-founder","test-founder","telegram","dm",None,None,0))
                payload={"native_text_v1":{"source":{"user_id":"test-founder","chat_id":"test-founder","platform":"telegram","chat_type":"dm"},"provenance":{"kind":"native"}}}
                c.execute("INSERT INTO session_admissions VALUES(?,?)",("tip",json.dumps(payload)))
            # The fixture runs without root; production retains the root-owner check.
            code=policy.BINDING.replace("st.st_uid==0","st.st_uid==os.geteuid()")
            def run():
                return subprocess.run([sys.executable,"-I","-B","-c",code,str(db),str(founder)],capture_output=True,text=True)
            result=run()
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout),{"route":"route","session":"tip","runtime_epoch":"7"})
            with sqlite3.connect(db) as c:
                c.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?,?,?)",("other","route2",None,"test-founder","test-founder","telegram","dm",None,None,0))
            self.assertNotEqual(run().returncode,0)
            with sqlite3.connect(db) as c:
                c.execute("DELETE FROM sessions WHERE id='other'")
                payload["native_text_v1"]["automation"]={}
                c.execute("UPDATE session_admissions SET payload_json=?",(json.dumps(payload),))
            self.assertNotEqual(run().returncode,0)


if __name__=="__main__":unittest.main()
