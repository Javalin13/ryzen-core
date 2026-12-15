"""Review-only native manual write fence against the exact upstream authority.

The installed file must match this Git blob. No installation or permission grant.
"""
import hashlib
from pathlib import Path
import sys

AUTHORITY_BLOB = '68699d28367bc938836b2818b3ba4c63281da6b7'
START = '    async def _admit_native(self, event, fence=None):\n'
ANCHOR = '''        native_write_started.set(True)  # shielded from here: a cancelled caller may still commit
        return await tracked_write(self, partial(
            self._admit_native_write, principal_id='messaging:' + identity, session_id=ref.session_id,
'''
HELPER = '''def _ryz3n_manual_fence(fence, guard):
    if guard is None:
        return fence

    def checked():
        if fence is not None:
            fence()
        from persistence.core.errors import AuthorityRefusal
        try:
            allowed = callable(guard) and guard() is True
        except Exception:
            allowed = False
        if not allowed:
            raise AuthorityRefusal("permission_denied", field="route",
                                   detail="AutoBridge manual authorization no longer valid")
    return checked


'''
REPLACEMENT = '''        fence = _ryz3n_manual_fence(fence, getattr(event, '_ryz3n_commit_guard', None))
        native_write_started.set(True)  # shielded from here: a cancelled caller may still commit
        return await tracked_write(self, partial(
            self._admit_native_write, principal_id='messaging:' + identity, session_id=ref.session_id,
'''


def blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()


def build(raw):
    if blob(raw) != AUTHORITY_BLOB:
        raise ValueError('installed native authority source differs')
    text = raw.decode('utf-8')
    if text.count(START) != 1 or text.count(ANCHOR) != 1:
        raise ValueError('native manual writer anchors differ')
    # Place helper before the actual class, not in the class body.
    marker = 'class SessionAuthority:'
    if text.count(marker) != 1:
        raise ValueError('native authority class differs')
    candidate = text.replace(marker, HELPER + marker, 1).replace(ANCHOR, REPLACEMENT, 1)
    compile(candidate, 'session_authority.py', 'exec')
    return candidate.encode('utf-8')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: build_manual_write_gate.py session_authority.py scratch_output.py')
    original, out = map(Path, sys.argv[1:])
    candidate = build(original.read_bytes())
    with out.open('xb') as f:
        f.write(candidate)
    print('REVIEW ONLY SHA256', hashlib.sha256(candidate).hexdigest())
