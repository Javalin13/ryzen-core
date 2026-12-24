#!/usr/bin/env python3
"""Independent LUX R05 acceptance tests. Offline, synthetic /proc and systemd.

Usage: python3 -B lux_r05_reference_tests.py /path/to/operational_writer_gate.py
Optional: --expected-sha256 HASH (pin the source being tested).
Run as an unprivileged user. No real process metadata or services are modified.
The candidate module is imported; use only reviewed candidate source.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True
ROOT = '/user.slice/user-1001.slice/user@1001.service'
INIT = ROOT + '/init.scope'
GATEWAY = ROOT + '/app.slice/hermes-gateway.service'
PEER = '/system.slice/ryz3n-violet-bridge-prime.service'
HELPER = '/usr/lib/systemd/systemd-executor'
MANAGER = '/usr/lib/systemd/systemd'
UID = 1001
CHILD, PARENT = 42001, 42000  # Synthetic identities, not today's live PIDs.
MODULE = None


class HostFixture:
    """All /proc reads are synthetic; no fallback to live /proc is allowed."""
    def __init__(self):
        self.processes = {}
        self.files = {}
        self.unreadable = set()
        self.units = [
            'hermes-gateway.service loaded active running',
            'gpg-agent.service loaded active running',
            'dbus.service loaded active running',
            'dbus.socket loaded active running',
            'gpg-agent.socket loaded active running',
        ]
        self.add(PARENT, MANAGER, 'systemd', INIT, ppid=1)
        self.add(CHILD, HELPER, '(sd-pam)', INIT, ppid=PARENT)
        self.add(42002, '/usr/bin/gpg-agent', 'gpg-agent', ROOT + '/app.slice/gpg-agent.service', ppid=PARENT)
        self.add(42003, '/usr/bin/dbus-daemon', 'dbus-daemon', ROOT + '/session.slice/dbus.service', ppid=PARENT)
        self.add(42004, '/usr/bin/python3', 'hermes', GATEWAY, ppid=PARENT)
        self.add(42005, '/usr/bin/python3', 'python3', PEER, ppid=1)
        self.register_executable('/usr/local/bin/systemd')  # Trusted owner, wrong binary path.
        self.register_executable('/usr/bin/other-helper')
        self.register_executable('/usr/local/bin/systemd-executor')

    def register_executable(self, exe):
        for p in (Path(exe), *Path(exe).parents):
            path = str(p)
            if path not in self.files:
                self.files[path] = self.make_stat(path == exe, len(self.files) + 10)

    @staticmethod
    def make_stat(regular, inode, uid=0, mode=0o755):
        return types.SimpleNamespace(st_uid=uid, st_gid=0,
            st_mode=(stat.S_IFREG if regular else stat.S_IFDIR) | mode,
            st_dev=1, st_ino=inode, st_size=0, st_mtime=0, st_mtime_ns=0)

    def add(self, pid, exe, comm, group, ppid, uid=UID):
        self.register_executable(exe)
        self.processes[pid] = dict(exe=exe, comm=comm, group=group, ppid=ppid,
                                   uids=(uid, uid, uid, uid), gids=(uid,)*4,
                                   ticks=pid * 10, caps=0)

    def proc_text(self, path):
        if path in self.unreadable:
            raise PermissionError(path)
        bits = path.split('/')
        if len(bits) != 4 or not bits[2].isdigit() or int(bits[2]) not in self.processes:
            raise FileNotFoundError(path)
        pid = int(bits[2]); p = self.processes[pid]; field = bits[3]
        if field == 'comm':
            return p['comm'] + '\n'
        if field == 'cgroup':
            return '0::' + p['group'] + '\n'
        if field == 'status':
            uids = '\t'.join(map(str, p['uids'])); gids = '\t'.join(map(str, p['gids']))
            caps = f"{p['caps']:016x}"
            return (f"Name:\t{p['comm']}\nState:\tS (sleeping)\nPid:\t{pid}\n"
                    f"PPid:\t{p['ppid']}\nUid:\t{uids}\nGid:\t{gids}\nGroups:\t1001\n"
                    f"CapInh:\t{caps}\nCapPrm:\t{caps}\nCapEff:\t{caps}\nCapAmb:\t{caps}\n")
        if field == 'stat':
            # After the closing ')' field 3 is index 0; starttime (22) is index 19.
            return f"{pid} ({p['comm']}) S {p['ppid']} " + ' '.join(['0']*17+[str(p['ticks'])]) + '\n'
        if field == 'cmdline':
            return (MANAGER + '\0--user\0' if pid == PARENT else p['comm'] + '\0')
        raise FileNotFoundError(path)

    @contextlib.contextmanager
    def installed(self):
        real_open, real_io_open = open, io.open
        real_stat, real_lstat, real_readlink = os.stat, os.lstat, os.readlink
        real_iterdir = Path.iterdir

        def synthetic_open(real, path, mode='r', *args, **kwargs):
            if isinstance(path, int):
                return real(path, mode, *args, **kwargs)
            path = os.fsdecode(path)
            if path == '/proc' or path.startswith('/proc/'):
                if any(c in mode for c in 'wax+'):
                    raise AssertionError('test candidate attempted to write synthetic /proc')
                data = self.proc_text(path)
                return io.BytesIO(data.encode()) if 'b' in mode else io.StringIO(data)
            return real(path, mode, *args, **kwargs)

        def synthetic_readlink(path, *args, **kwargs):
            path = os.fsdecode(path)
            if path in self.unreadable:
                raise PermissionError(path)
            if path.startswith('/proc/'):
                bits = path.split('/')
                if len(bits) == 4 and bits[2].isdigit() and bits[3] == 'exe' and int(bits[2]) in self.processes:
                    return self.processes[int(bits[2])]['exe']
                raise FileNotFoundError(path)
            if path in self.files:
                raise OSError(22, 'not a symbolic link', path)
            if path.startswith('/usr/'):
                raise FileNotFoundError(path)
            return real_readlink(path, *args, **kwargs)

        def synthetic_stat(real, path, *args, **kwargs):
            if isinstance(path, int):
                return real(path, *args, **kwargs)
            path = os.fsdecode(path)
            if path in self.unreadable:
                raise PermissionError(path)
            if path in self.files:
                return self.files[path]
            if path == '/proc':
                return self.make_stat(False, 2)
            if path.startswith('/proc/'):
                bits = path.split('/')
                if len(bits) >= 3 and bits[2].isdigit() and int(bits[2]) in self.processes:
                    pid = int(bits[2])
                    if len(bits) == 3:
                        return self.make_stat(False, pid, UID)
                    if len(bits) == 4 and bits[3] == 'exe':
                        target = self.processes[pid]['exe']
                        if real is real_lstat or not kwargs.get('follow_symlinks', True):
                            return types.SimpleNamespace(st_uid=UID, st_gid=UID,
                                st_mode=stat.S_IFLNK|0o777, st_dev=1, st_ino=pid)
                        return self.files[target]
                    self.proc_text(path)  # Fail for undefined metadata.
                    return self.make_stat(True, pid, UID, 0o444)
                raise FileNotFoundError(path)
            if path.startswith('/usr/'):
                raise FileNotFoundError(path)
            return real(path, *args, **kwargs)

        def synthetic_iterdir(path):
            if str(path) == '/proc':
                return iter(Path('/proc') / str(pid) for pid in sorted(self.processes))
            return real_iterdir(path)

        def synthetic_systemctl(command, *args, **kwargs):
            if 'list-units' in command:
                out = '\n'.join(self.units) + '\n'
            elif 'show' in command and 'user@1001.service' in command and any('MainPID' in x for x in command):
                out = str(PARENT) + '\n' if '--value' in command else f'MainPID={PARENT}\n'
            else:
                raise AssertionError(f'unexpected subprocess in reference test: {command!r}')
            return out if kwargs.get('text') or kwargs.get('universal_newlines') else out.encode()

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch('builtins.open', side_effect=lambda *a, **k: synthetic_open(real_open, *a, **k)))
            stack.enter_context(mock.patch('io.open', side_effect=lambda *a, **k: synthetic_open(real_io_open, *a, **k)))
            stack.enter_context(mock.patch('os.readlink', side_effect=synthetic_readlink))
            stack.enter_context(mock.patch('os.stat', side_effect=lambda *a, **k: synthetic_stat(real_stat, *a, **k)))
            stack.enter_context(mock.patch('os.lstat', side_effect=lambda *a, **k: synthetic_stat(real_lstat, *a, **k)))
            stack.enter_context(mock.patch.object(Path, 'iterdir', synthetic_iterdir))
            stack.enter_context(mock.patch.object(subprocess, 'check_output', side_effect=synthetic_systemctl))
            yield

    def row(self, pid=CHILD):
        p = self.processes[pid]
        return pid, p['group'], p['exe']

    def service(self, stopped=False):
        return types.SimpleNamespace(command=['systemctl', '--user'], group=GATEWAY, stopped=lambda: stopped)


class LUXReferenceTests(unittest.TestCase):
    def setUp(self):
        self.host = HostFixture()
        self.child = self.host.processes[CHILD]
        self.parent = self.host.processes[PARENT]

    def classify(self, row=None, phase='preflight'):
        return MODULE.classify(self.host.row() if row is None else row, GATEWAY, (PEER,), phase)

    def reject(self, row=None):
        with self.assertRaises(RuntimeError):
            self.classify(row)

    def test_01_D07_qualified_result_must_reach_classifier_return(self):
        # Isolate D07: the qualification result is deliberately forced True only
        # in this wiring test. Real metadata qualification is tested separately.
        with self.host.installed(), mock.patch.object(MODULE, 'qualify_systemd_executor', return_value=True) as q:
            self.assertEqual(self.classify(), 'infrastructure')
            q.assert_called_once_with(HELPER, CHILD)

    def test_02_D08_valid_raw_sd_pam_metadata_qualifies(self):
        with self.host.installed():
            self.assertTrue(MODULE.qualify_systemd_executor(HELPER, CHILD))

    def test_03_full_valid_helper_classifies(self):
        with self.host.installed():
            self.assertEqual(self.classify(), 'infrastructure')

    def test_04_rejected_qualification_must_not_fall_through(self):
        with self.host.installed(), mock.patch.object(MODULE, 'qualify_systemd_executor', return_value=False):
            self.reject()

    def test_05_wrong_role_only(self):
        self.child['comm'] = 'session_helper'
        with self.host.installed():
            self.reject()

    def test_06_wrong_effective_uid_only(self):
        self.child['uids'] = (UID, 1002, UID, UID)
        with self.host.installed():
            self.reject()

    def test_07_wrong_child_cgroup_only(self):
        self.child['group'] = ROOT
        with self.host.installed():
            self.reject()

    def test_08_wrong_kernel_cgroup_despite_correct_row(self):
        row = self.host.row()
        self.child['group'] = ROOT + '/other.scope'
        with self.host.installed():
            self.reject(row)

    def test_09_wrong_parent_executable_same_comm(self):
        self.parent['exe'] = '/usr/local/bin/systemd'
        with self.host.installed():
            self.reject()

    def test_10_wrong_parent_effective_uid_only(self):
        self.parent['uids'] = (UID, 1002, UID, UID)
        with self.host.installed():
            self.reject()

    def test_11_wrong_parent_cgroup_only(self):
        self.parent['group'] = '/init.scope'
        with self.host.installed():
            self.reject()

    def test_12_wrong_parent_comm_only(self):
        self.parent['comm'] = 'other'
        with self.host.installed():
            self.reject()

    def test_13_untrusted_parent_file_ownership(self):
        self.host.files[MANAGER].st_uid = UID
        with self.host.installed():
            self.reject()

    def test_14_untrusted_helper_file_ownership(self):
        self.host.files[HELPER].st_uid = UID
        with self.host.installed():
            self.reject()

    def test_15_group_writable_helper_ancestor(self):
        self.host.files['/usr/lib/systemd'].st_mode |= 0o020
        with self.host.installed():
            self.reject()

    def test_16_wrong_helper_executable_only(self):
        self.child['exe'] = '/usr/local/bin/systemd-executor'
        with self.host.installed():
            self.reject()

    def test_17_missing_or_unreadable_metadata(self):
        for pid, field in ((CHILD, 'status'), (CHILD, 'comm'), (CHILD, 'cgroup'),
                           (PARENT, 'comm'), (PARENT, 'status'), (PARENT, 'cgroup'), (PARENT, 'exe')):
            with self.subTest(pid=pid, field=field):
                self.host.unreadable = {f'/proc/{pid}/{field}'}
                with self.host.installed():
                    self.reject()
        self.host.unreadable.clear()
        row = self.host.row()
        del self.host.processes[CHILD]
        with self.host.installed():
            self.reject(row)

    def test_18_existing_infrastructure_real_classification(self):
        with self.host.installed():
            for pid in (PARENT, 42002, 42003):
                with self.subTest(pid=pid):
                    self.assertEqual(self.classify(self.host.row(pid)), 'infrastructure')

    def test_19_existing_infrastructure_still_requires_trusted_exe(self):
        self.host.files['/usr/bin/gpg-agent'].st_uid = UID
        with self.host.installed():
            self.reject(self.host.row(42002))

    def test_20_peer_and_gateway_positive_results(self):
        with self.host.installed():
            self.assertEqual(self.classify(self.host.row(42005)), 'peer')
            self.assertEqual(self.classify(self.host.row(42004)), 'gateway')
            with self.assertRaises(RuntimeError):
                self.classify(self.host.row(42004), phase='stopped')

    def test_21_inventory_preflight_and_before_stop(self):
        with self.host.installed():
            for phase in ('preflight', 'before_stop'):
                with self.subTest(phase=phase):
                    self.assertEqual(MODULE.inventory(self.host.service(), (('peer', UID, PEER),), phase),
                                     {'infrastructure': 4, 'gateway': 1, 'peer': 1})

    def test_22_inventory_stopped_phase(self):
        del self.host.processes[42004]
        self.host.units = [u for u in self.host.units if not u.startswith('hermes-gateway.service ')]
        with self.host.installed():
            self.assertEqual(MODULE.inventory(self.host.service(True), (('peer', UID, PEER),), 'stopped'),
                             {'infrastructure': 4, 'peer': 1})

    def test_23_unknown_activators_still_block(self):
        for unit in ('unreviewed.socket loaded active listening', 'unreviewed.timer loaded active waiting'):
            with self.subTest(unit=unit):
                self.host.units.append(unit)
                try:
                    with self.host.installed(), self.assertRaises(RuntimeError):
                        MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')
                finally:
                    self.host.units.pop()

    def test_24_process_snapshot_change_still_blocks(self):
        # Remove the new helper to isolate the pre-existing stability guard.
        del self.host.processes[CHILD]
        with self.host.installed():
            before = MODULE.relevant_processes()
            changed = before[:-1]
            with mock.patch.object(MODULE, 'relevant_processes', side_effect=[before, changed]):
                with self.assertRaisesRegex(RuntimeError, 'potential writer set changed'):
                    MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')

    def test_25_unknown_writer_still_blocks(self):
        with self.host.installed():
            self.reject((43000, ROOT + '/app.slice/unknown.service', '/usr/bin/python3'))


    def test_26_unknown_writer_blocks_inventory(self):
        self.host.add(43000, '/usr/bin/python3', 'python3', ROOT + '/app.slice/unknown.service', ppid=PARENT)
        with self.host.installed(), self.assertRaisesRegex(RuntimeError, 'unreviewed potential source writer'):
            MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')

    def test_27_unknown_activators_block_for_correct_reason(self):
        for unit, reason in (
                ('unreviewed.socket loaded active listening', 'unreviewed user socket'),
                ('unreviewed.timer loaded active waiting', 'active user automatic trigger'),
                ('unreviewed.path loaded active waiting', 'active user automatic trigger'),
                ('unreviewed.service loaded active running', 'unreviewed active user service')):
            with self.subTest(unit=unit):
                self.host.units.append(unit)
                try:
                    with self.host.installed(), self.assertRaisesRegex(RuntimeError, reason):
                        MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')
                finally:
                    self.host.units.pop()

    def test_28_active_unit_without_gateway_process_blocks(self):
        del self.host.processes[42004]
        with self.host.installed(), self.assertRaisesRegex(RuntimeError, 'gateway process not observed'):
            MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')

    def test_29_stopped_service_with_remaining_gateway_blocks(self):
        self.host.units = [u for u in self.host.units if not u.startswith('hermes-gateway.service ')]
        with self.host.installed(), self.assertRaisesRegex(RuntimeError, 'gateway process remains'):
            MODULE.inventory(self.host.service(True), (('peer', UID, PEER),), 'stopped')

    def test_30_unreadable_writer_metadata_blocks_inventory(self):
        self.host.unreadable.add('/proc/42004/exe')
        with self.host.installed(), self.assertRaises(PermissionError):
            MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')

    def test_31_starttime_change_blocks_inventory(self):
        with self.host.installed():
            before = MODULE.relevant_processes()
            after = tuple(row[:3] + (row[3] + 1,) if row[0] == CHILD else row for row in before)
            with mock.patch.object(MODULE, 'relevant_processes', side_effect=[before, after]):
                with self.assertRaisesRegex(RuntimeError, 'potential writer set changed'):
                    MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')

    def test_32_unit_snapshot_change_blocks_inventory(self):
        with self.host.installed():
            before = MODULE.active_units(self.host.service().command)
            after = tuple(x for x in before if x != 'gpg-agent.socket')
            with mock.patch.object(MODULE, 'active_units', side_effect=[before, after]):
                with self.assertRaisesRegex(RuntimeError, 'active user units changed'):
                    MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')

    def test_33_malformed_unit_output_blocks_inventory(self):
        self.host.units.append('malformed.service')
        with self.host.installed(), self.assertRaisesRegex(RuntimeError, 'malformed user unit inventory'):
            MODULE.inventory(self.host.service(), (('peer', UID, PEER),), 'preflight')


def main():
    global MODULE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--expected-sha256')
    args = parser.parse_args()
    source = args.candidate.resolve(strict=True)
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    print(f'CANDIDATE={source}\nCANDIDATE_SHA256={digest}', flush=True)
    print(f'REFERENCE_TEST_SHA256={hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}', flush=True)
    if args.expected_sha256 and digest != args.expected_sha256.lower():
        raise SystemExit('BLOCKED: candidate SHA256 mismatch')
    compile(raw, str(source), 'exec')
    spec = importlib.util.spec_from_file_location('lux_candidate_writer_gate', source)
    MODULE = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = MODULE
    # Execute exactly the bytes whose hash was printed, not a second file read.
    exec(compile(raw, str(source), 'exec'), MODULE.__dict__)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LUXReferenceTests)
    result = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
    print(f'ACCEPTANCE={"GREEN" if result.wasSuccessful() else "RED"}', flush=True)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
