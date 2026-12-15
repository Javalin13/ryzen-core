"""Produce a review copy of the exact installed gateway; never install it.

Usage: python build_manual_gateway.py /path/run_inbound.py /path/session_authority.py output.py
The native queued-commit callback must match the reviewed upstream implementation.
"""
import hashlib
from pathlib import Path
import sys

GATEWAY_SHA256 = '92fd5dafcac582f48ee024ac6fb0116a36ff5ea9d87072c2c66497cc8224c021'
AUTHORITY_BLOB = '68699d28367bc938836b2818b3ba4c63281da6b7'
START = '        _ryz_mission = None\n        # RYZ3N: authenticated reviewed mission; native agent execution.\n'
END = '        _quick_key = self._session_key_for_source(source)\n'
VERIFY_START = '            if _ryz_mission is not None:\n'
VERIFY_END = '            return _authority_reply\n'
REPLACEMENT = '''        # RYZ3N: authenticated reviewed mission; shared native claim lifecycle.
        if (not is_internal and not getattr(event, "_fifo_only", False)
                and (event.text or "").strip().casefold() == "consume"
                and getattr(getattr(source, "platform", None), "value", None) == "telegram"
                and getattr(source, "chat_type", None) == "dm"
                and not getattr(source, "is_bot", False)):
            try:
                from pathlib import Path as _ControlPath
                import importlib as _control_import
                import sys as _control_sys
                import stat as _control_stat
                _control = _ControlPath("/opt/ryz3n-prime-control")
                _info = _control.lstat()
                if not _control_stat.S_ISDIR(_info.st_mode) or _info.st_uid != 0 or _info.st_mode & 0o022:
                    return "BLOCKED: untrusted PRIME control directory."
                _founder = (_control / "founder.id").read_text().strip()
                if (str(source.user_id) == _founder == str(source.chat_id)
                        and self._is_user_authorized_for_source(source)):
                    # No import from mutable mission worktrees; only reviewed installed source.
                    for _name in ("autobridge_manual_host", "autobridge_native_ingress",
                                  "autobridge_wake", "mission_publication_gate", "master_alignment_guard",
                                  "dispatch_freshness", "worklist_context", "mission_context_integration",
                                  "mission_context"):
                        _path = _control / (_name + ".py")
                        _info = _path.lstat()
                        if not _control_stat.S_ISREG(_info.st_mode) or _info.st_uid != 0 or _info.st_mode & 0o022:
                            return "BLOCKED: untrusted PRIME control source."
                        _cached = _control_sys.modules.get(_name)
                        if _cached is not None and getattr(_cached, "__file__", None) != str(_path):
                            return "BLOCKED: conflicting PRIME control import."
                    if str(_control) not in _control_sys.path:
                        _control_sys.path.insert(0, str(_control))
                    if _control_sys.path[0] != str(_control):
                        return "BLOCKED: unexpected PRIME control import order."
                    _manual = _control_import.import_module("autobridge_manual_host")
                    if _manual.__file__ != str(_control / "autobridge_manual_host.py"):
                        return "BLOCKED: unexpected manual binding source."
                    return await _manual.manual_consume(self, event, source)
            except Exception:
                return "BLOCKED: native master consume unavailable."
'''


def git_blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()


def transform(text):
    if any(text.count(x) != 1 for x in (START, VERIFY_START)):
        raise ValueError('unexpected installed mission anchors')
    a = text.index(START)
    b = text.index(END, a)
    c = text.index(VERIFY_START, b)
    d = text.index(VERIFY_END, c)
    candidate = text[:a] + REPLACEMENT + text[b:c] + text[d:]
    if '_ryz_mission' in candidate:
        raise ValueError('legacy mission reference remains')
    return candidate


def build(gateway, authority):
    if hashlib.sha256(gateway).hexdigest() != GATEWAY_SHA256:
        raise ValueError('installed gateway differs')
    if git_blob(authority) != AUTHORITY_BLOB:
        raise ValueError('installed native queued-commit hook not yet qualified')
    result = transform(gateway.decode('utf-8')).encode('utf-8')
    compile(result, 'run_inbound.py', 'exec')
    return result


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    gateway, authority, output = map(Path, sys.argv[1:])
    # Exclusive output creation, no overwrite of a live or previously reviewed file.
    raw = build(gateway.read_bytes(), authority.read_bytes())
    with output.open('xb') as stream:
        stream.write(raw)
    print('REVIEW ONLY SHA256', hashlib.sha256(raw).hexdigest())


if __name__ == '__main__':
    main()
