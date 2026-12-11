"""Review-only exact-source transformation of the native Hermes loop watcher.

No installation, policy creation, network or live execution. Run on a copy or
write a new scratch output. A nonmatching installed native source is a blocker.
"""
import hashlib
from pathlib import Path
import sys

GOALS_BLOB = '9ed33b92517af0a48f47811572d7ba5821983883'
AUTOMATION_BLOB = 'd7a26b46fa110e12ef3757249a2e594626cdea94'
START = '    async def _loop_wakeup_watcher(self, interval: float = 15.0) -> None:\n'
ANCHOR = '''        while self._running:
            try:
                # Multiplex resolution walks the filesystem off-loop; a stalled walk on the loop
'''
REPLACEMENT = '''        while self._running:
            try:
                # RYZ3N: a bounded tick in the existing supervised watcher, disabled by default.
                # Launch-profile scope only; never inject into secondary Owner profiles.
                from pathlib import Path as _ControlPath
                _control = _ControlPath("/opt/ryz3n-prime-control")
                if (_control / "autowake-canary.json").exists():
                    import sys as _control_sys
                    import stat as _control_stat
                    import importlib as _control_import
                    _info = _control.lstat()
                    if not _control_stat.S_ISDIR(_info.st_mode) or _info.st_uid != 0 or _info.st_mode & 0o022:
                        raise PermissionError("untrusted AutoBridge control directory")
                    for _name in ("autobridge_auto_host", "autobridge_manual_host", "autobridge_hermes_route",
                                  "autobridge_native_ingress", "autobridge_wake", "mission_publication_gate",
                                  "master_alignment_guard", "dispatch_freshness", "worklist_context",
                                  "mission_context_integration", "mission_context"):
                        _path = _control / (_name + ".py")
                        _info = _path.lstat()
                        if not _control_stat.S_ISREG(_info.st_mode) or _info.st_uid != 0 or _info.st_mode & 0o022:
                            raise PermissionError("untrusted AutoBridge source")
                        _cached = _control_sys.modules.get(_name)
                        if _cached is not None and getattr(_cached, "__file__", None) != str(_path):
                            raise PermissionError("conflicting AutoBridge import")
                    if str(_control) not in _control_sys.path:
                        _control_sys.path.insert(0, str(_control))
                    if _control_sys.path[0] != str(_control):
                        raise PermissionError("unexpected AutoBridge import order")
                    _auto = _control_import.import_module("autobridge_auto_host")
                    if _auto.__file__ != str(_control / "autobridge_auto_host.py"):
                        raise PermissionError("unexpected AutoBridge module")
                    async with _scope(None):
                        _auto.schedule_tick(self)
            except Exception:
                # AutoBridge failure cannot disable ordinary native loop work.
                logger.warning("RYZ3N AutoBridge watcher refused")
            try:
                # Multiplex resolution walks the filesystem off-loop; a stalled walk on the loop
'''


def blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()


def build(goals, automation):
    if blob(goals) != GOALS_BLOB or blob(automation) != AUTOMATION_BLOB:
        raise ValueError('installed native producer/automation source differs; review before wiring')
    text = goals.decode('utf-8')
    if text.count(START) != 1:
        raise ValueError('watcher anchor differs')
    start = text.index(START)
    if text[start:].count(ANCHOR) != 1:
        raise ValueError('watcher loop anchor differs')
    candidate = (text[:start] + text[start:].replace(ANCHOR, REPLACEMENT, 1)).encode('utf-8')
    compile(candidate, 'run_goals.py', 'exec')
    return candidate


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('usage: build_auto_watcher.py run_goals.py session_automation.py scratch_output.py')
    a, b, out = map(Path, sys.argv[1:])
    candidate = build(a.read_bytes(), b.read_bytes())
    with out.open('xb') as f:
        f.write(candidate)
    print('REVIEW ONLY SHA256', hashlib.sha256(candidate).hexdigest())
