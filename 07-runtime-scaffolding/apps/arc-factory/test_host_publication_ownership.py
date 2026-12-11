"""Offline tests for the pinned actual dispatcher transformation."""
import ast
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import stat

sys.path.insert(0, str(Path(__file__).resolve().parent / "diagnostics"))
try:
    import install_publication_ownership as installer
    from mission_context_integration import (
        parse_publication_policy, select_publication_mode, AGENT_PUBLISHED,
        RUNNER_PUBLISHED,
    )
finally:
    sys.path.pop(0)

FIXTURE = b'''def verify(cycle, base):
    return "unchanged"
def main():
    if sys.argv[1:]==["--selftest"]:selftest();return
    if len(sys.argv)==4 and sys.argv[1]=="--verify":
        verify(sys.argv[2],sys.argv[3]);return
    s,raw=snapshot()
    current=active_task(raw)
    task_blob=dict(s.blobs)["TO_PRIME.md"]
    if sys.argv[1:]==["--prompt"]:
        cycle="mission-"+uuid.uuid4().hex
        scratch=tempfile.mkdtemp(prefix="ryz3n-prime-mission-")
        work=scratch+"/checkout"
        git("worktree","add","--detach",work,s.head)
        from worklist_context import worklist_context
        current += '\\n\\n' + worklist_context(s.head, work)
        from mission_context_integration import publisher_instruction
        current += '\\n\\n' + publisher_instruction(cycle, s.head, work)
        print("Founder authenticated Consume. "+cycle+" "+s.head+" Preserve OS access controls. Publish via /usr/bin/python3 -I /opt/ryz3n-prime-control/bridge_sync.py publish --base "+s.head+" --blob "+task_blob+" --id "+cycle+" --status AMBER (or BLOCKED; report GREEN or RED only when evidence warrants), with sanitized factual report on stdin. The native gateway independently checks that exact receipt before final Sync. No old receipt or unsupported completion. Current task follows:\\n"+current)
    elif not sys.argv[1:]:print("MATCH")
    else:raise ValueError()
'''


class HostPublicationTests(unittest.TestCase):
    def test_patch_preserves_verifier_and_removes_competing_command(self):
        new = installer.patch_dispatch(FIXTURE)
        self.assertIn(b"publication_mode=select_publication_mode(task_blob)", new)
        self.assertNotIn(b"bridge_sync.py publish", new)
        self.assertIn(b"Preserve OS access controls", new)
        self.assertEqual(ast.dump(ast.parse(FIXTURE).body[0]),
                         ast.dump(ast.parse(new).body[0]))
        compile(new, "dispatch", "exec")

    def test_unexpected_or_already_patched_source_refused(self):
        for raw in (FIXTURE.replace(b"Publish via", b"Another command"),
                    installer.patch_dispatch(FIXTURE)):
            with self.assertRaises(RuntimeError):
                installer.patch_dispatch(raw)

    def test_embedded_module_matches_reviewed_bytes(self):
        module = Path(__file__).resolve().parent / "diagnostics/mission_context_integration.py"
        self.assertEqual(installer.NEW_INTEGRATION.encode(), module.read_bytes())
        self.assertEqual(installer.blob(module.read_bytes()), installer.NEW_INTEGRATION_BLOB)

    def test_policy_exact_digest_only(self):
        b = "a" * 40
        self.assertEqual(parse_publication_policy(b"{}"), {})
        self.assertEqual(parse_publication_policy(
            ('{"'+b+'":"runner_published"}').encode()), {b: RUNNER_PUBLISHED})
        for raw in (b'[]', b'{"x":"runner_published"}',
                    ('{"'+b+'":"agent_published"}').encode(),
                    ('{"'+b+'":"runner_published","'+b+'":"runner_published"}').encode()):
            with self.assertRaises(ValueError):
                parse_publication_policy(raw)

    def test_missing_policy_defaults_and_unsafe_directory_blocks(self):
        fake = Mock(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
        with patch.object(Path, "lstat", side_effect=[fake, FileNotFoundError]):
            self.assertEqual(select_publication_mode("a"*40), AGENT_PUBLISHED)
        fake.st_mode = stat.S_IFDIR | 0o775
        with patch.object(Path, "lstat", return_value=fake):
            with self.assertRaises(PermissionError):
                select_publication_mode("a"*40)
