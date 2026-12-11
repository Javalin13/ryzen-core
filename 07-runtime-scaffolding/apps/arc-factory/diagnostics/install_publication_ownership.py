"""Founder-operated, hash-pinned integration into the existing PRIME dispatcher.

Default is check-only. --apply requires root and an idle PRIME. No restart,
mission dispatch, policy activation, network, publisher call or new privileges.
The receipt verifier and existing authorization checks are not modified.
"""
import ast
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile

ROOT = Path("/opt/ryz3n-prime-control")
DISPATCH_SHA256 = "c89f2550285f71ffd36dd884e07768a54968750ab9ef7cdce094fc1f620704a0"
INTEGRATION_BLOB = "5856291a6721834e0c04fef841e094e3c65bfc6b"
CONTEXT_BLOB = "fedc1c51586e58fb8972bc6047b03e1bb1758868"
NEW_INTEGRATION = "#!/usr/bin/env python3\n\"\"\"Reviewed-source candidate: construct a shell-safe publisher example at ingress.\n\nDoes not change authentication, freshness checks, native tool policy or receipt\nverification. Not a deployed native tool. The caller must pass the actual admitted\ncycle, base and checkout, not model-generated values.\n\"\"\"\nimport shlex\nimport json\nimport re\nimport stat\nfrom pathlib import Path\nfrom mission_context import MissionContext\n\nAGENT_PUBLISHED = \"agent_published\"\nRUNNER_PUBLISHED = \"runner_published\"\n\ndef parse_publication_policy(raw):\n    \"\"\"Only exact, reviewed directive blobs can select runner-owned publication.\"\"\"\n    def unique(pairs):\n        result = {}\n        for key, value in pairs:\n            if key in result:\n                raise ValueError(\"duplicate publication policy entry\")\n            result[key] = value\n        return result\n    if len(raw) > 16384:\n        raise ValueError(\"publication policy too large\")\n    data = json.loads(raw, object_pairs_hook=unique)\n    if not isinstance(data, dict) or any(\n            not re.fullmatch(r\"[a-f0-9]{40}\", key)\n            or value != RUNNER_PUBLISHED for key, value in data.items()):\n        raise ValueError(\"invalid publication policy\")\n    return data\n\n\ndef select_publication_mode(blob, policy_path=Path(\n        \"/opt/ryz3n-prime-control/publication_modes.json\")):\n    \"\"\"Root-owned policy is an execution-mode choice, never an authority grant.\"\"\"\n    if not re.fullmatch(r\"[a-f0-9]{40}\", blob):\n        raise ValueError(\"invalid directive blob\")\n    policy_path = Path(policy_path)\n    parent = policy_path.parent.lstat()\n    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022:\n        raise PermissionError(\"untrusted publication policy directory\")\n    try:\n        info = policy_path.lstat()\n    except FileNotFoundError:\n        return AGENT_PUBLISHED\n    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:\n        raise PermissionError(\"untrusted publication policy\")\n    with policy_path.open(\"rb\") as stream:\n        raw = stream.read(16385)\n    return parse_publication_policy(raw).get(blob, AGENT_PUBLISHED)\n\n\ndef publisher_instruction(cycle, base, checkout, *, publication_mode=AGENT_PUBLISHED):\n    \"\"\"Use exactly one publication owner selected by the trusted host.\n\n    Never derive publication_mode from model text or grant new authority.\n    Caller must remove any competing generic publisher instructions from its\n    prompt. Existing receipt verification and refusal paths remain mandatory.\n    \"\"\"\n    if publication_mode not in (AGENT_PUBLISHED, RUNNER_PUBLISHED):\n        raise ValueError(\"unknown publication ownership\")\n    ctx = MissionContext.from_checkout(cycle, base, checkout)\n    if publication_mode == RUNNER_PUBLISHED:\n        return (\n            \"The reviewed runner owns publication for this admitted mission. \"\n            \"Invoke the reviewed runner once using its pinned arguments. \"\n            \"After the runner returns, report its actual result. \"\n            \"Do not invoke the publisher separately, overwrite a receipt, \"\n            \"retry an uncertain effect, or invent completion. \"\n            \"The native gateway independently verifies the exact receipt. \"\n            \"If the runner fails, preserve artifacts and report the blocker.\"\n        )\n    argv, _ = ctx.publication(\"AMBER\", \"example\")\n    # Use a fixed command prefix and a concrete, nonempty illustrative report.\n    # Actual report and status must reflect observed execution, never the example.\n    prefix = shlex.join(argv[:-2])\n    return (\n        \"Publisher correlation is already resolved by the mission controller. \"\n        \"After actual work, provide your own sanitized factual report and actual status. \"\n        \"Do not publish this illustrative report. \"\n        \"Use terminal with a command of the following form, replacing the report text \"\n        \"and status with your actual evidence and disposition:\\n\"\n        \"printf '%s\\\\n' 'Actual factual evidence here' | \" + prefix + \" --status AMBER\\n\"\n        \"Never use angle-bracket placeholders or omit stdin. \"\n        \"Receipt verification is unchanged.\"\n    )\n\ndef selftest():\n    from unittest.mock import patch\n    cycle, base, blob = \"mission-\"+\"a\"*32, \"b\"*40, \"c\"*40\n    with patch(\"subprocess.check_output\", side_effect=[base, blob]):\n        instruction = publisher_instruction(cycle, base, \"/unused\")\n    assert \"--base \"+base in instruction\n    assert \"--blob \"+blob in instruction\n    assert \"--id \"+cycle in instruction\n    assert \"printf\" in instruction\n    assert \"Do not publish this illustrative report\" in instruction\n    with patch(\"subprocess.check_output\", side_effect=[base, blob]):\n        owned = publisher_instruction(cycle, base, \"/unused\",\n                                      publication_mode=RUNNER_PUBLISHED)\n    assert \"Do not invoke the publisher separately\" in owned\n    assert \"bridge_sync.py\" not in owned\n    assert \"independently verifies\" in owned\n    try:\n        publisher_instruction(cycle, base, \"/unused\", publication_mode=\"unknown\")\n    except ValueError:\n        pass\n    else:\n        raise AssertionError(\"unknown publication mode accepted\")\n    print(\"PASS: pinned publisher instruction and exclusive ownership; no execution or publication\")\n\nif __name__ == \"__main__\":\n    import sys\n    if sys.argv[1:] != [\"--selftest\"]:\n        raise SystemExit(\"Use --selftest\")\n    selftest()\n"
NEW_INTEGRATION_BLOB = "fe11226d7baadefa3a338708e27c2649f4f2d027"

IMPORT = "from mission_context_integration import publisher_instruction"
CALL = "publisher_instruction(cycle, s.head, work)"
START = "Publish via /usr/bin/python3 -I /opt/ryz3n-prime-control/bridge_sync.py publish --base "
END = "The native gateway independently checks that exact receipt before final Sync."
REPLACEMENT = ("Follow the single publication instruction supplied below. "
               "The native gateway independently checks that exact receipt before final Sync.")


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def patch_dispatch(raw):
    text = raw.decode("utf-8")
    require(all(text.count(x) == 1 for x in (IMPORT, CALL, START, END)),
            "unexpected dispatcher anchors")
    before = ast.parse(text)
    pos = text.index(START)
    end = text.index(END, pos) + len(END)
    text = text[:pos] + REPLACEMENT + text[end:]
    text = text.replace(IMPORT, IMPORT + ", select_publication_mode")
    text = text.replace(CALL, "publisher_instruction(cycle, s.head, work, publication_mode=select_publication_mode(task_blob))")
    after = ast.parse(text)
    def outside_main(tree):
        return [ast.dump(node) for node in tree.body
                if not (isinstance(node, ast.FunctionDef) and node.name == "main")]
    require(outside_main(before) == outside_main(after), "non-main code changed")
    old_main = next(n for n in before.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    new_main = next(n for n in after.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    require(len(old_main.body) == len(new_main.body), "main structure changed")
    # All outer admission/verification statements except --prompt are identical.
    for a, b in zip(old_main.body, new_main.body):
        if ast.dump(a) != ast.dump(b):
            require(isinstance(a, ast.If) and isinstance(b, ast.If)
                    and ast.dump(a.test) == ast.dump(b.test)
                    and "--prompt" in ast.unparse(a.test)
                    and [ast.dump(x) for x in a.orelse] == [ast.dump(x) for x in b.orelse],
                    "unexpected main change")
    compile(text, "dispatch_freshness.py", "exec")
    return text.encode()


def safe(path, *, directory=False):
    st = path.lstat()
    require((stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))
            and st.st_uid == 0 and not st.st_mode & 0o022,
            "unsafe control path: " + path.name)
    return st


def atomic(path, raw, original):
    fd, tmp = tempfile.mkstemp(prefix=".ryz-owner-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchown(stream.fileno(), original.st_uid, original.st_gid)
            os.fchmod(stream.fileno(), stat.S_IMODE(original.st_mode))
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    require(sys.argv[1:] in (["--check"], ["--apply"]), "use --check or --apply")
    require(os.geteuid() == 0, "Founder root terminal required")
    safe(ROOT, directory=True)
    dispatch = ROOT / "dispatch_freshness.py"
    integration = ROOT / "mission_context_integration.py"
    context = ROOT / "mission_context.py"
    files = (dispatch, integration)
    stats = {p: safe(p) for p in files}
    safe(context)
    old = {p: p.read_bytes() for p in files}
    require(hashlib.sha256(old[dispatch]).hexdigest() == DISPATCH_SHA256,
            "installed dispatcher SHA256 differs; stop")
    require(blob(old[integration]) == INTEGRATION_BLOB,
            "installed integration differs; stop")
    require(blob(context.read_bytes()) == CONTEXT_BLOB,
            "installed MissionContext differs; stop")
    policy = ROOT / "publication_modes.json"
    # No pre-existing policy may be silently overwritten or activated.
    require(not os.path.lexists(policy), "publication policy already exists; review first")
    new = {dispatch: patch_dispatch(old[dispatch]),
           integration: NEW_INTEGRATION.encode("utf-8")}
    require(blob(new[integration]) == NEW_INTEGRATION_BLOB, "integration blob mismatch")
    compile(new[integration], str(integration), "exec")
    print("PASS: exact installed input hashes, patch anchors and syntax; verifier unchanged")
    if sys.argv[1:] == ["--check"]:
        return
    backup = Path(tempfile.mkdtemp(prefix="backup-r01-publication-", dir=ROOT))
    for p in files:
        (backup / p.name).write_bytes(old[p])
    print("BACKUP=" + str(backup), flush=True)
    changed = []
    try:
        for p in (integration, dispatch):
            require(p.read_bytes() == old[p], "source changed during installation")
            changed.append(p)
            atomic(p, new[p], stats[p])
        for p in files:
            require(p.read_bytes() == new[p], "installed readback mismatch")
    except Exception:
        for p in reversed(changed):
            atomic(p, old[p], stats[p])
        raise
    print("PASS: installed and read back; no runner policy active")
    for p in files:
        print(hashlib.sha256(p.read_bytes()).hexdigest(), p)
    print("No mission dispatched. No restart. Hold Consume until next reviewed policy.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("BLOCKED: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
