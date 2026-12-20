import base64
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import prepare_lux_identity as p


class IdentityTests(unittest.TestCase):
    def test_sudo_denied(self):
        self.assertEqual(p.sudo_result(1,b"User prime is not allowed to run sudo on host.example.",b""),"DENIED")

    def test_sudo_live_explicit_denial_exit_zero(self):
        self.assertEqual(p.sudo_result(0,b"User prime is not allowed to run sudo on pilot-host.example.\n",b""),"DENIED")

    def test_sudo_denial_with_grant_refused(self):
        raw=b"User prime is not allowed to run sudo on pilot-host.example.\n(ALL) NOPASSWD: ALL"
        self.assertEqual(p.sudo_result(0,raw,b""),"GRANTED_OR_REQUIRES_REVIEW")

    def test_sudo_other_account_denial_refused(self):
        self.assertEqual(p.sudo_result(0,b"User another is not allowed to run sudo on host.",b""),"GRANTED_OR_REQUIRES_REVIEW")

    def test_sudo_nonstandard_exit_refused(self):
        self.assertEqual(p.sudo_result(2,b"User prime is not allowed to run sudo on host.",b""),"UNKNOWN")

    def test_sudo_denial_plus_stderr_refused(self):
        self.assertEqual(p.sudo_result(0,b"User prime is not allowed to run sudo on host.",b"warning"),"GRANTED_OR_REQUIRES_REVIEW")

    def test_sudo_granted(self):
        self.assertEqual(p.sudo_result(0,b"anything",b""),"GRANTED_OR_REQUIRES_REVIEW")

    def test_sudo_unknown(self):
        self.assertEqual(p.sudo_result(1,b"",b"sudo: unable to initialize policy"),"UNKNOWN")

    def test_https_remote_sanitized(self):
        self.assertEqual(p.transport(b"https://example:fake-secret@github.com/org/repo.git"),("https",True))

    def test_https_no_userinfo(self):
        self.assertEqual(p.transport(b"https://github.com/org/repo.git"),("https",False))

    def test_ssh_remote(self):
        self.assertEqual(p.transport(b"git@github.com:org/repo.git"),("ssh-scp",True))

    def test_invalid_remote(self):
        self.assertEqual(p.transport(b"\xff"),("unknown",False))

    def test_ed25519_validation(self):
        raw=p.SPKI+bytes(range(32))
        self.assertEqual(p.verify_ed25519(raw),p.sha(raw))

    def test_ed25519_wrong_alg(self):
        with self.assertRaises(p.Refused):p.verify_ed25519(bytes(44))

    def test_ed25519_wrong_length(self):
        with self.assertRaises(p.Refused):p.verify_ed25519(p.SPKI+bytes(31))

    def test_pilot_key_reuse_denied(self):
        raw=base64.b64decode("MCowBQYDK2VwAyEA7l9OdDrCrrWRoZfv3uT4ifgjJn/V8Mq7sDM4DoMF6Uw=")
        with self.assertRaises(p.Refused):p.verify_ed25519(raw)

    def test_ssh_key_format(self):
        raw=bytes(range(32))
        blob=bytes.fromhex("0000000b")+b"ssh-ed25519"+bytes.fromhex("00000020")+raw
        line="ssh-ed25519 "+base64.b64encode(blob).decode()+" comment"
        self.assertEqual(p.deploy_key_raw(line),raw)

    def test_ssh_bad_format(self):
        with self.assertRaises(p.Refused):p.deploy_key_raw("ssh-ed25519 AAAA")

    def test_readonly_pilot_binding(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"ledger.sqlite"
            c=b"fixture-challenge";a=b"fixture-ack"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE pilot(singleton INTEGER,state TEXT,challenge BLOB,envelope BLOB,envelope_sha TEXT)")
                db.execute("INSERT INTO pilot VALUES(1,'acknowledged',?,?,?)",(c,a,p.sha(a)))
            with patch.object(p,"PILOT_CHALLENGE",p.sha(c)),patch.object(p,"PILOT_ACK",p.sha(a)):
                p.pilot_binding(path)
                with sqlite3.connect(path) as db:
                    db.execute("UPDATE pilot SET state='pending'")
                with self.assertRaises(p.Refused):p.pilot_binding(path)

    def test_tampered_pilot_ack_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"ledger.sqlite";c=b"challenge";a=b"ack"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE pilot(singleton INTEGER,state TEXT,challenge BLOB,envelope BLOB,envelope_sha TEXT)")
                db.execute("INSERT INTO pilot VALUES(1,'acknowledged',?,?,?)",(c,b"tampered",p.sha(a)))
            with patch.object(p,"PILOT_CHALLENGE",p.sha(c)),patch.object(p,"PILOT_ACK",p.sha(a)):
                with self.assertRaises(p.Refused):p.pilot_binding(path)

    def test_write_new_no_replace(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"public"
            p.write_new(path,b"public-only",0o640)
            self.assertEqual(path.read_bytes(),b"public-only")
            self.assertEqual(path.stat().st_mode&0o777,0o640)
            with self.assertRaises(FileExistsError):p.write_new(path,b"replacement")
            self.assertEqual(path.read_bytes(),b"public-only")

    def test_capability_boundary_tamper(self):
        fake=b"MainPID=123\nActiveState=active\n"
        status="Uid:\t1001\t1001\t1001\t1001\nCapEff:\t0001\nCapPrm:\t0000\nCapAmb:\t0000\nCapInh:\t0000\n"
        with patch.object(p,"as_user",return_value=[]),patch.object(p,"checked",return_value=fake),patch.object(p.Path,"read_text",return_value=status):
            with self.assertRaises(p.Refused):p.prime_gateway()

    def test_no_production_scope(self):
        self.assertNotEqual(p.SIGNER,p.DEPLOY)
        self.assertNotEqual(p.POLICY.parent,p.ROOT)
        self.assertNotEqual(p.PILOT.parent,p.ROOT)

if __name__=="__main__":unittest.main()
