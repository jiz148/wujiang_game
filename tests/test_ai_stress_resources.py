"""Resource protection tests; no AI stress workload or server is launched."""
import contextlib
import ctypes
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tools import ai_stress as audit
from wujiang.tools import ai_stress_resources as resources


def healthy():
    return dict(system={'available': True, 'physical_available_bytes': 8 * 1024**3,
                'commit_bytes': 8 * 1024**3, 'commit_limit_bytes': 32 * 1024**3},
                coordinator={'private_bytes': 100 * resources.MIB}, workers=[])


class ResourceGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_private_commit_and_system_commit_are_separate_from_rss(self):
        snapshot = healthy()
        snapshot['coordinator']['rss_bytes'] = 10 * resources.MIB
        snapshot['coordinator']['private_bytes'] = 1024 * resources.MIB
        self.assertEqual(resources.pressure_reason(snapshot, {}), 'coordinator_memory_high')
        snapshot = healthy()
        snapshot['system']['commit_bytes'] = 30 * 1024**3
        self.assertEqual(resources.pressure_reason(snapshot, {}), 'system_commit_high')
        snapshot = healthy()
        snapshot['system']['physical_available_bytes'] = 1024**3
        self.assertEqual(resources.pressure_reason(snapshot, {}), 'physical_memory_low')

    def test_missing_or_failed_samples_are_not_treated_as_healthy(self):
        self.assertEqual(resources.pressure_reason({'error': 'query failed'}, {}), 'resource_probe_failed')
        self.assertEqual(resources.pressure_reason({'system': {'available': True}}, {}), 'resource_probe_failed')

    def test_pressure_evidence_is_persisted_and_latched_after_recovery(self):
        recorder = resources.ResourceRecorder(self.root, {}, {}, max_bytes=1)
        high = healthy(); high['system']['commit_bytes'] = 31 * 1024**3
        with mock.patch.object(recorder, 'sample', side_effect=[healthy(), high, healthy()]):
            recorder.record(); recorder.record(); recorder.record()
        self.assertEqual(recorder.trip_reason, 'system_commit_high')
        self.assertEqual(json.loads(recorder.path.read_text(encoding='utf-8'))['guard_reason'], 'system_commit_high')
        self.assertTrue(recorder.path.with_suffix('.previous.jsonl').exists())

    def test_probe_and_recording_errors_stop_dispatch_instead_of_silent_loss(self):
        recorder = resources.ResourceRecorder(self.root, {}, {})
        with mock.patch.object(recorder, 'sample', side_effect=OSError('counter unavailable')):
            recorder.record()
        self.assertEqual(recorder.trip_reason, 'resource_probe_failed')
        self.assertIn('counter unavailable', recorder.last_snapshot['error'])
        recorder = resources.ResourceRecorder(self.root, {}, {})
        with mock.patch.object(recorder, 'sample', return_value=healthy()), \
                mock.patch.object(Path, 'open', side_effect=PermissionError('log locked')):
            recorder.record()
        self.assertEqual(recorder.trip_reason, 'resource_log_failed')

    def test_coordinator_pressure_stops_before_claim_and_skips_heavy_report(self):
        store = audit.Store(self.root / 'progress.sqlite3')
        self.addCleanup(store.connection.close)
        config = dict(workers=1, memory_mb=768, hours=.001, job_seconds=1,
                      max_jobs=None, profile_top=0, keep_inputs=1)
        store.connection.execute('INSERT INTO revisions VALUES(?,?,?)', ('r', json.dumps(config), '{}'))
        key = store.add('r', 'full', 'focus', 'mixed-contact')
        store.connection.commit()
        high = healthy(); high['system']['commit_bytes'] = 31 * 1024**3
        with mock.patch.object(resources.ResourceRecorder, 'sample', return_value=high), \
                mock.patch.object(audit, 'start_child', side_effect=AssertionError('must not start')), \
                mock.patch.object(audit, 'write_report', side_effect=AssertionError('no full report under pressure')), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(audit.execute(self.root, store, 'r', self.root, config), 2)
        self.assertEqual(store.rows('r')[0]['id'], key)
        self.assertEqual(store.rows('r')[0]['status'], 'pending')
        self.assertEqual(audit.read_json(self.root / 'resource-stop.json')['resource_reason'], 'system_commit_high')

    @unittest.skipUnless(os.name == 'nt', 'Windows guarded assignment')
    def test_failed_job_assignment_stops_only_the_new_owned_worker(self):
        process = mock.Mock()
        process.poll.return_value = None
        group = mock.Mock(limits_required=True, limits={'hard_limits': True})
        group.assign.return_value = False
        directory = self.root / 'artifacts/probe/attempt-1'
        with mock.patch.object(audit.subprocess, 'Popen', return_value=process):
            child = audit.start_child(self.root, {'kind': 'full'}, directory, group)
        self.assertEqual(child['stop_reason'], 'error')
        self.assertIn('Cannot enforce', child['startup_error'])
        process.kill.assert_called_once()
        self.assertTrue(child['log'].closed)

    def test_allocation_failure_under_hard_cap_is_a_resource_limit(self):
        directory = self.root / 'artifacts/probe/attempt-1'
        directory.mkdir(parents=True)
        audit.atomic_json(directory / 'result.json', {'status': 'error', 'error': 'MemoryError: allocation failed'})
        (directory / 'worker.log').write_text('', encoding='utf-8')
        child = dict(process=mock.Mock(returncode=1), directory=directory,
                     request={'kind': 'full'}, peak_rss=0, job_object=True,
                     resource_limits={'hard_limits': True})
        status, result, error = audit.child_result(self.root, child, {'workers': 1}, None)
        self.assertEqual((status, error), ('memory_limit', 'memory_limit'))
        self.assertEqual(result['error_detail'], 'MemoryError: allocation failed')

    @unittest.skipUnless(os.name == 'nt', 'Windows resource APIs')
    def test_real_resource_counters_use_system_commit_and_private_bytes(self):
        system, process = resources.system_resources(), resources.process_memory()
        self.assertTrue(system['available'])
        self.assertGreater(system['commit_limit_bytes'], 0)
        self.assertGreaterEqual(system['physical_bytes'], system['physical_available_bytes'])
        self.assertGreater(process['private_bytes'], 0)
        self.assertGreaterEqual(process['peak_private_bytes'], process['private_bytes'])

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Object limits')
    def test_real_job_rejects_allocation_before_large_memory_is_committed(self):
        group = audit.ChildGroup(memory_mb=32, workers=1, cpu_percent=5)
        self.addCleanup(group.close)
        self.assertTrue(group.handle, 'Windows must support the requested hard limits')
        # No stress: one tiny interpreter waits for assignment, then attempts
        # an allocation larger than its32MiB cap. The OS must reject it.
        code = "import sys\nsys.stdin.readline()\ntry:\n x=bytearray(96*1024*1024)\n print('unguarded')\nexcept MemoryError:\n print('memory_limit_enforced')\n"
        child = subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        try:
            self.assertTrue(group.assign(child))
            out, err = child.communicate('go\n', timeout=4)
            self.assertEqual(child.returncode, 0, err)
            self.assertIn('memory_limit_enforced', out)
            self.assertTrue(group.memory_exceeded(child))
            from ctypes import wintypes as w
            class Cpu(ctypes.Structure):
                _fields_ = [('flags', w.DWORD), ('rate', w.DWORD)]
            query = group.api.QueryInformationJobObject
            query.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
            query.restype = w.BOOL
            cpu = Cpu()
            self.assertTrue(query(group.handle, 15, ctypes.byref(cpu), ctypes.sizeof(cpu), None))
            self.assertEqual((cpu.flags, cpu.rate), (5, 500))
        finally:
            group.close()
            if child.poll() is None:
                child.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                child.wait(timeout=.2)


if __name__ == '__main__':
    unittest.main()
