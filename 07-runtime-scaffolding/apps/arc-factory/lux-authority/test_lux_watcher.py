import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
import lux_watcher as w

class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old=os.umask(0o077)
        self.addCleanup(os.umask,old)
        self.path=Path(self.tmp.name)
        self.key=self.path/"key.pem"
        w.checked(["/usr/bin/openssl","genpkey","-algorithm","ED25519","-out",self.key],"key")
        self.pub=w.checked(["/usr/bin/openssl","pkey","-in",self.key,"-pubout","-outform","DER"],"pub")
        self.now=2000000000
        self.b=w.new_batch(self.now,w.sha(self.pub))
        self.commit="a"*40
        self.db=self.path/"db.sqlite"
        self.calls=[]
    def fetch(self,b,i):
        self.calls.append(i)
        return self.commit,w.canon(w.request(b,i))
    def process(self,fetch=None,now=None):
        return w.process_one(self.db,self.b,self.pub,self.key,fetch or self.fetch,lambda:self.now if now is None else now)
    def test_two_slots_order_restart_and_replay(self):
        self.assertEqual(self.process(),"ACK_0")
        self.assertEqual(self.process(),"ACK_1")
        self.assertEqual(self.process(),"COMPLETE")
        self.assertEqual(self.calls,[0,1])
    def test_no_request(self):
        self.assertEqual(self.process(lambda *_:None),"WAITING")
        self.assertEqual(self.process(),"ACK_0")
    def test_wrong_request_is_not_consumed(self):
        with self.assertRaises(w.Refused):
            self.process(lambda b,i:(self.commit,w.canon(w.request(b,1))))
        self.assertEqual(self.process(),"ACK_0")
    def test_expired_before_fetch(self):
        self.assertEqual(self.process(now=self.now+w.TTL),"EXPIRED")
        self.assertEqual(self.calls,[])
    def test_future_batch(self):
        self.assertEqual(self.process(now=self.now-1),"EXPIRED")
    def test_wrong_key(self):
        self.b["key_id"]="a"*64
        with self.assertRaises(w.Refused):self.process()
    def test_duplicate_nonce(self):
        self.b["slots"][1]["nonce"]=self.b["slots"][0]["nonce"]
        with self.assertRaises(w.Refused):self.process()
    def test_duplicate_json(self):
        with self.assertRaises(w.Refused):w.parse(b'{"a":1,"a":2}')
    def test_noncanonical(self):
        with self.assertRaises(w.Refused):w.parse(b'{"a": 1}')
    def test_oversize(self):
        with self.assertRaises(w.Refused):w.parse(b' '*9000)
    def test_bad_signature(self):
        self.process()
        with sqlite3.connect(self.db) as db:
            raw=db.execute("select envelope from ack").fetchone()[0]
            e=w.parse(raw)
            e["signature"]="A"*86+"=="
            db.execute("update ack set envelope=?",(w.canon(e),))
        with self.assertRaises(w.Refused):self.process()
    def test_remote_failure_rolls_back(self):
        def error(*_):raise w.Refused("network error")
        with self.assertRaises(w.Refused):self.process(error)
        self.assertEqual(self.process(),"ACK_0")
    def test_production_instruction_rejected(self):
        def malicious(b,i):
            r=w.request(b,i);r["decision"]="GREEN"
            return self.commit,w.canon(r)
        with self.assertRaises(w.Refused):self.process(malicious)
    def test_empty_ledger_rejects_bad_commit(self):
        with self.assertRaises(w.Refused):
            self.process(lambda b,i:("not-a-commit",w.canon(w.request(b,i))))
    def test_new_batch_cannot_reuse_old_ledger(self):
        self.process()
        self.b=w.new_batch(self.now,w.sha(self.pub))
        with self.assertRaises(w.Refused):self.process()
    def test_historical_ack_after_expiration_verifies(self):
        self.process()
        self.process()
        self.assertEqual(self.process(now=self.now+w.TTL+1),"COMPLETE")
    def test_symlink_ledger_rejected(self):
        (self.path/"outside").touch()
        self.db.symlink_to(self.path/"outside")
        with self.assertRaises(w.Refused):self.process()

if __name__=="__main__":unittest.main()
