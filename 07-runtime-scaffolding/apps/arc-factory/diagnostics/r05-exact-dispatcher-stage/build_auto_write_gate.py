"""Build the scoped native AutoBridge write gate against exact Hermes source.

Review output only. No installation, runtime changes, or policy activation.
"""
import hashlib
from pathlib import Path
import sys

AUTOMATION_BLOB = 'd7a26b46fa110e12ef3757249a2e594626cdea94'
START = 'async def admit_automation(authority, adapter, event, identity, replaces=None, fold=None, *, replay=None):\n'
ANCHOR = '''        gate = authority.gate_refusal()
        if gate is None and replay is not None and replay.existing_only:
'''
HELPER = '''def _ryz3n_auto_write_gate(authority, identity, replay):
    """Preserve native gate; only the private AutoBridge producer adds its host check."""
    gate = authority.gate_refusal()
    if gate is not None:
        return gate
    try:
        parts = json.loads(identity)
    except (ValueError, TypeError):
        return gate
    if not isinstance(parts, list) or not parts or parts[0] != "ryz3n-autowake":
        return gate
    guard = getattr(replay, "ryz3n_commit_guard", None)
    try:
        if callable(guard) and guard() is True:
            return None
    except Exception:
        pass
    return GateRefusal("permission_denied", field="route",
                       detail="AutoBridge standing authorization no longer valid")


'''
REPLACEMENT = '''        gate = _ryz3n_auto_write_gate(authority, identity, replay)
        if gate is None and replay is not None and replay.existing_only:
'''


def blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()


def build(raw):
    if blob(raw) != AUTOMATION_BLOB:
        raise ValueError('installed native automation source differs')
    text = raw.decode('utf-8')
    if text.count(START) != 1 or text.count(ANCHOR) != 1:
        raise ValueError('native writer anchors differ')
    candidate = text.replace(START, HELPER + START, 1).replace(ANCHOR, REPLACEMENT, 1)
    compile(candidate, 'session_automation.py', 'exec')
    return candidate.encode('utf-8')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: build_auto_write_gate.py session_automation.py scratch_output.py')
    original, out = map(Path, sys.argv[1:])
    candidate = build(original.read_bytes())
    with out.open('xb') as f:
        f.write(candidate)
    print('REVIEW ONLY SHA256', hashlib.sha256(candidate).hexdigest())
