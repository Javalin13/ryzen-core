import base64
import concurrent.futures
import json
from pathlib import Path
import tempfile
import unittest

import lux_ack_transport as t


class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keydir=tempfile.TemporaryDirectory()
        for name in ("trusted","foreign"):
            key=Path(cls.keydir.name)/name
            assert t.openssl("genpkey","-algorithm","ED25519","-out",key).returncode==0
            assert t.openssl("pkey","-in",key,"-pubout","-outform","DER","-out",str(key)+".der").returncode==0
        cls.private=Path(cls.keydir.name)/"trusted"
        cls.public=Path(str(cls.private)+".der").read_bytes()
        cls.other=Path(cls.keydir.name)/"foreign"

    @classmethod
    def tearDownClass(cls):
        cls.keydir.cleanup()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"ledger.sqlite"
        self.ledger=t.PilotLedger(self.db,self.public)
        self.now=1800000000
        self.challenge=self.ledger.init(self.now)
        self.ack=t.sign_for_pilot(self.challenge,self.private,self.public,self.now+1)

    def verify(self,ack=None,expected=None,now=None):
        return t.verify(self.ack if ack is None else ack,
                        self.challenge if expected is None else expected,
                        self.public,self.now+2 if now is None else now)

    def changed(self,fn):
        value=json.loads(self.ack)
        fn(value)
        return t.canonical(value)

    def test_valid(self):
        self.assertEqual(self.verify(),t.sha(t.canonical(self.challenge)))

    def test_durable_accept(self):
        self.assertEqual(self.ledger.consume(self.ack,self.now+2),t.sha(self.ack))
        reopened=t.PilotLedger(self.db,self.public)
        self.assertEqual(reopened.status()["state"],"acknowledged")
        self.assertEqual(reopened.status()["envelope_sha256"],t.sha(self.ack))

    def test_replay(self):
        self.ledger.consume(self.ack,self.now+2)
        with self.assertRaises(t.Refusal):self.ledger.consume(self.ack,self.now+2)

    def test_no_rearm(self):
        self.ledger.consume(self.ack,self.now+2)
        with self.assertRaises(t.Refusal):self.ledger.init(self.now+3)

    def test_pending_init_idempotent(self):
        self.assertEqual(self.ledger.init(self.now+1),self.challenge)

    def test_foreign_key(self):
        wrong=t.sign_for_pilot(self.challenge,self.other,self.public,self.now+1)
        with self.assertRaises(t.Refusal):self.verify(wrong)

    def test_signature_tamper(self):
        def change(obj):
            sig=bytearray(base64.b64decode(obj["signature"]));sig[0]^=1
            obj["signature"]=base64.b64encode(sig).decode()
        with self.assertRaises(t.Refusal):self.verify(self.changed(change))

    def test_decision_tamper(self):
        with self.assertRaises(t.Refusal):
            self.verify(self.changed(lambda x:x["body"].update(decision="accepted")))

    def test_scope_tamper(self):
        with self.assertRaises(t.Refusal):
            self.verify(self.changed(lambda x:x["body"]["challenge"].update(scope="production")))

    def test_receipt_tamper(self):
        with self.assertRaises(t.Refusal):
            self.verify(self.changed(lambda x:x["body"]["challenge"]["binding"].update(receipt="0"*40)))

    def test_other_nonce_signed_correctly(self):
        alternate=t.challenge(self.now,self.public)
        other=t.sign_for_pilot(alternate,self.private,self.public,self.now+1)
        with self.assertRaises(t.Refusal):self.verify(other)

    def test_expired(self):
        with self.assertRaises(t.Refusal):self.verify(now=self.now+t.TTL)

    def test_signed_in_future(self):
        with self.assertRaises(t.Refusal):self.verify(now=self.now)

    def test_duplicate_keys(self):
        with self.assertRaises(t.Refusal):self.verify(b'{"body":{},"body":{},"signature":""}')

    def test_noncanonical(self):
        with self.assertRaises(t.Refusal):self.verify(self.ack+b"\n")

    def test_oversized(self):
        with self.assertRaises(t.Refusal):self.verify(b' '*8193)

    def test_no_state_change_on_bad_ack(self):
        with self.assertRaises(t.Refusal):self.ledger.consume(b'{}',self.now+2)
        self.assertEqual(self.ledger.status()["state"],"pending")

    def test_concurrent_replay(self):
        def attempt(_):
            try:self.ledger.consume(self.ack,self.now+2);return True
            except t.Refusal:return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt,range(2))),[False,True])

    def test_pinned_public_key(self):
        self.assertEqual(t.key_id(t.PUBLIC_DER),t.KEY_ID)
        with self.assertRaises(t.Refusal):t.key_id(b"not-a-key")

    def test_invalid_key_type(self):
        with self.assertRaises(t.Refusal):t.key_id(t.SPKI_PREFIX[:-1]+b"0"+bytes(32))

    def test_unknown_field(self):
        with self.assertRaises(t.Refusal):
            self.verify(self.changed(lambda x:x["body"].update(extra=True)))

    def test_no_production_scope_in_challenge(self):
        self.assertEqual(self.challenge["scope"],"transport-test-only")
        self.assertEqual(json.loads(self.ack)["body"]["decision"],"ACK_TEST_ONLY")


if __name__=="__main__":unittest.main()
