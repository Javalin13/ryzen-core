"""Synthetic and actual local-Git fixtures; never contact GitHub or credentials."""
import base64
from pathlib import Path
import os
import shlex
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from autobridge_native_ingress import PinnedMission
from lux_core_git_observer import (CORE_URL, MAIN_REF, FETCH_DEPTH, checked_head,
    ordinary_blob, observe_with_runner, observe_current, public_identity, isolated_env)
from lux_native_examiner import EvidenceRefused
from lux_receipt_examiner import git_blob

DIRECTIVE=b"approved fixture\n"
RECEIPT=b"fixture receipt\n"
BASE="1"*40
HEAD="2"*40
MISSION=PinnedMission("3"*64,BASE,git_blob(DIRECTIVE),"mission-"+"4"*32)


class FakeGit:
    def __init__(self):
        self.heads=[HEAD,HEAD]
        self.calls=[]
        self.overrides={}
    def __call__(self,*args):
        self.calls.append(args)
        if args in self.overrides:return self.overrides[args]
        if args[0]=="ls-remote":return (self.heads.pop(0)+"\t"+MAIN_REF+"\n").encode()
        if args[0]=="fetch":return b""
        if args[0]=="rev-parse":return (HEAD+"\n").encode()
        if args[0]=="merge-base":return b""
        if args==("cat-file","-t",BASE):return b"commit\n"
        if args[0]=="ls-tree":
            raw=DIRECTIVE if args[-1]=="TO_PRIME.md" else RECEIPT
            return ("100644 blob "+git_blob(raw)+"\t"+args[-1]+"\n").encode()
        if args[0]=="cat-file":
            raw=DIRECTIVE if args[-1]==git_blob(DIRECTIVE) else RECEIPT
            return (str(len(raw))+"\n").encode() if args[1]=="-s" else raw
        raise AssertionError(args)


class ObserverTests(unittest.TestCase):
    def test_exact_observation_and_no_push(self):
        runner=FakeGit()
        obs=observe_with_runner(runner,MISSION,HEAD)
        self.assertEqual(obs.before,obs.after)
        self.assertEqual(obs.receipt,RECEIPT)
        self.assertTrue(obs.base_ancestor_verified)
        self.assertIn(("fetch","--quiet","--no-tags","--no-recurse-submodules",
                       "--depth="+str(FETCH_DEPTH),CORE_URL,MAIN_REF),runner.calls)
        self.assertTrue(all(c[0]!="push" for c in runner.calls))

    def test_current_head_different(self):
        r=FakeGit();r.heads=["5"*40,HEAD]
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,MISSION,HEAD)

    def test_head_advances_after_read(self):
        r=FakeGit();r.heads=[HEAD,"5"*40]
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,MISSION,HEAD)

    def test_fetched_head_different(self):
        r=FakeGit();r.overrides[("rev-parse","--verify","FETCH_HEAD^{commit}")]=("5"*40+"\n").encode()
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,MISSION,HEAD)

    def test_non_commit_base(self):
        r=FakeGit();r.overrides[("cat-file","-t",BASE)]=b"blob\n"
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,MISSION,HEAD)

    def test_symlink_bridge_rejected(self):
        r=FakeGit();r.overrides[("ls-tree",HEAD,"--","FROM_PRIME.md")]=(
            "120000 blob "+git_blob(RECEIPT)+"\tFROM_PRIME.md\n").encode()
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,MISSION,HEAD)

    def test_blob_content_tampering(self):
        r=FakeGit();r.overrides[("cat-file","blob",git_blob(RECEIPT))]=b"X"*len(RECEIPT)
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,MISSION,HEAD)

    def test_oversize_blob_refused(self):
        r=FakeGit();r.overrides[("cat-file","-s",git_blob(RECEIPT))]=b"999999999\n"
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,MISSION,HEAD)

    def test_invalid_main_ref(self):
        r=FakeGit();r.overrides[("ls-remote","--exit-code",CORE_URL,MAIN_REF)]=(
            HEAD+"\trefs/heads/other\n").encode()
        with self.assertRaises(EvidenceRefused):checked_head(r)

    def test_directive_hash_mismatch(self):
        r=FakeGit()
        changed=PinnedMission(MISSION.digest,BASE,"5"*40,MISSION.cycle)
        with self.assertRaises(EvidenceRefused):observe_with_runner(r,changed,HEAD)

    def test_non_lux_caller_refused_before_transport(self):
        with patch("lux_core_git_observer.os.geteuid",return_value=1001):
            with self.assertRaises(EvidenceRefused):observe_current(MISSION,HEAD)

    def test_clean_environment_and_pinned_ssh(self):
        with patch.dict(os.environ,{"SSH_AUTH_SOCK":"/untrusted","GIT_CONFIG_COUNT":"1","GIT_DIR":"/other"}):
            e=isolated_env("/scratch","/key","/known")
        self.assertNotIn("SSH_AUTH_SOCK",e);self.assertNotIn("GIT_CONFIG_COUNT",e)
        self.assertNotIn("GIT_DIR",e)
        self.assertEqual(e["GIT_CONFIG_GLOBAL"],"/dev/null")
        cmd=shlex.split(e["GIT_SSH_COMMAND"])
        self.assertIn("IdentityAgent=none",cmd);self.assertIn("IdentitiesOnly=yes",cmd)
        self.assertIn("StrictHostKeyChecking=yes",cmd);self.assertIn("/key",cmd)

    def test_exact_public_identity(self):
        wire=struct.pack(">I",11)+b"ssh-ed25519"+struct.pack(">I",32)+b"x"*32
        key=b"ssh-ed25519 "+base64.b64encode(wire)
        self.assertEqual(public_identity(key+b" comment\n"),key)
        with self.assertRaises(EvidenceRefused):public_identity(b"ssh-ed25519 eA==")

    def test_unreviewed_path_rejected(self):
        with self.assertRaises(EvidenceRefused):ordinary_blob(FakeGit(),HEAD,"unreviewed")

    def test_real_git_transport_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); origin=root/"origin"; work=root/"work"; reader=root/"reader"
            def git(folder,*args):
                return subprocess.check_output(["/usr/bin/git","-C",str(folder),*args],
                    stderr=subprocess.DEVNULL,timeout=15)
            for path in (origin,work,reader):path.mkdir()
            git(origin,"init","--bare","--quiet");git(work,"init","-b","main","--quiet");git(reader,"init","--bare","--quiet")
            git(work,"config","user.name","fixture");git(work,"config","user.email","fixture@example.invalid")
            (work/"TO_PRIME.md").write_bytes(DIRECTIVE);(work/"FROM_PRIME.md").write_bytes(b"old\n")
            git(work,"add",".");git(work,"commit","-m","fixture directive")
            base=git(work,"rev-parse","HEAD").decode().strip()
            (work/"FROM_PRIME.md").write_bytes(RECEIPT)
            git(work,"commit","-am","fixture receipt");head=git(work,"rev-parse","HEAD").decode().strip()
            git(work,"push",str(origin),"HEAD:refs/heads/main")
            def adapter(*args):
                # Test-only explicit substitution; production URL is immutable.
                return git(reader,*[origin.as_uri() if value==CORE_URL else value for value in args])
            mission=PinnedMission(MISSION.digest,base,MISSION.blob,MISSION.cycle)
            obs=observe_with_runner(adapter,mission,head)
            self.assertEqual(obs.receipt,RECEIPT)
            self.assertEqual(obs.directive,DIRECTIVE)
