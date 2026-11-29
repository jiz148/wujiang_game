"""Bounded logging regressions; no high-pressure AI job or server."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tools import ai_stress as audit
from wujiang.tools import ai_stress_debug as debug
from wujiang.tools import ai_stress_resources as resources


class FreezeDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_journal_fsync_and_rotation_preserve_order_and_last_context(self):
        journal = debug.DurableJournal(self.root / 'debug.jsonl', max_bytes=1)
        journal.write('start', job='frozen-job')
        journal.write('boundary', skill='skill-code')
        previous = json.loads(journal.path.with_suffix('.previous.jsonl').read_text())
        latest = json.loads(journal.path.read_text())
        self.assertEqual((previous['sequence'], latest['sequence']), (1, 2))
        self.assertEqual(latest['data']['skill'], 'skill-code')
        self.assertGreater(latest['monotonic'], 0)

    def test_event_metadata_and_payload_reserved_keys_never_collide(self):
        journal = debug.DurableJournal(self.root / 'event.jsonl')
        supplied = dict(pid=1234, sequence=99, monotonic=-1, cpu_seconds=-1,
                        time_utc='caller-time', event='caller-event', schema=17, data={'nested': True})
        journal.write('worker.start.end', **supplied)
        row = json.loads(journal.path.read_text())
        self.assertEqual(row['data'], supplied)
        self.assertEqual((row['schema'], row['pid'], row['sequence'], row['event']),
                         (2, os.getpid(), 1, 'worker.start.end'))

    def test_debug_coordinator_launch_save_report_cleanup_logs_preserve_worker_pid(self):
        store = audit.Store(self.root / 'progress.sqlite3')
        self.addCleanup(store.connection.close)
        config = dict(workers=1, hours=.001, job_seconds=1, memory_mb=768, keep_inputs=1,
                      max_jobs=1, scenarios=['mixed-contact'], seeds=[17], profile_top=0, debug_freeze=True)
        store.connection.execute('INSERT INTO revisions VALUES(?,?,?)', ('r', json.dumps(config), '{"heroes":[]}'))
        key = store.add('r', 'full', 'focus', 'mixed-contact')
        store.connection.commit()
        def start(source, request, directory, group):
            directory.mkdir(parents=True)
            (directory / 'worker.log').write_text('')
            audit.atomic_json(directory / 'result.json', {'status': 'ok', 'median_ms': 1})
            process = mock.Mock(pid=1234, returncode=0)
            process.poll.return_value = 0
            return dict(process=process, log=io.StringIO(), directory=directory, request=request,
                        started=time.monotonic(), progress_mtime=0, peak_rss=0, job_object=True)
        group = SimpleNamespace(close=mock.Mock())
        with mock.patch.object(audit, 'ChildGroup', return_value=group), \
                mock.patch.object(audit, 'start_child', side_effect=start), \
                mock.patch.object(audit, 'process_rss', return_value=0), \
                mock.patch.object(resources.ResourceRecorder, 'sample',
                    return_value={'system': {'available': False}, 'coordinator': {}, 'workers': []}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(audit.execute(self.root, store, 'r', self.root, config), 0)
        rows = store.rows('r')
        self.assertEqual((rows[0]['id'], rows[0]['status']), (key, 'ok'))
        events = [json.loads(t) for p in (self.root / 'resource-logs').glob('*.events.jsonl')
                  for t in p.read_text().splitlines()]
        launch = next(e for e in events if e['event'] == 'worker.start.end')
        self.assertEqual((launch['pid'], launch['data']['pid']), (os.getpid(), 1234))
        self.assertIn('worker.result.saved', [e['event'] for e in events])
        self.assertIn('run.end', [e['event'] for e in events])
        group.close.assert_called_once()
        summary = audit.read_json(self.root / 'summary.json')
        self.assertEqual(summary['diagnostic_instrumented_jobs'], 1)
        self.assertEqual(summary['slow_full'], [])

    @unittest.skipUnless(hasattr(sys, 'monitoring'), 'Python 3.12 monitoring')
    def test_cooperative_boundary_reads_own_arguments_and_cleans_up_on_error(self):
        def subject(actor, action):
            if action.get('fail'):
                raise ValueError('original failure')
            return 17
        journal = debug.DurableJournal(self.root / 'worker.jsonl')
        monitor = debug.CooperativeBreadcrumbs(journal, {subject.__code__: 'skill.score'}, interval=0)
        before = [sys.monitoring.get_tool(i) for i in (3, 4)]
        with self.assertRaisesRegex(ValueError, 'original failure'):
            with monitor:
                self.assertEqual(subject(SimpleNamespace(hero_code='hero'), {'code': 'skill'}), 17)
                subject(SimpleNamespace(hero_code='hero'), {'code': 'skill', 'fail': True})
        self.assertEqual([sys.monitoring.get_tool(i) for i in (3, 4)], before)
        rows = [json.loads(t) for t in journal.path.read_text().splitlines()]
        boundaries = [r for r in rows if r['event'] == 'boundary']
        self.assertEqual(len(boundaries), 2)
        self.assertEqual((boundaries[0]['data']['hero'], boundaries[0]['data']['skill']), ('hero', 'skill'))
        self.assertTrue(boundaries[0]['data']['callers'][0]['function'].endswith('subject'))

    def test_launcher_imports_frozen_worker_and_keeps_debug_in_live_file(self):
        source = self.root / 'frozen'
        package = source / 'src/wujiang/tools'
        package.mkdir(parents=True)
        (package.parent / '__init__.py').write_text('')
        (package / '__init__.py').write_text('')
        (package / 'ai_stress_worker.py').write_text(
            "import json,sys\nfrom pathlib import Path\n"
            "def execute_request(*args): return (17,1)\n"
            "def run_job(spec,directory,progress):\n progress('stub')\n return {'status':'ok','worker_file':__file__}\n"
            "def main():\n p=Path(sys.argv[1]); s=json.loads(p.read_text()); r=run_job(s,p.parent,lambda *a,**k:None); "
            "(p.parent/'result.json').write_text(json.dumps(r)); return 0\n")
        request = self.root / 'request.json'
        request.write_text(json.dumps({'source': str(source), 'job_id': 'stub'}))
        result = subprocess.run([sys.executable, str(Path(debug.__file__)), str(request)], cwd=source,
            env=os.environ | {'PYTHONPATH': str(source / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'},
            capture_output=True, text=True, timeout=4,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads((self.root / 'result.json').read_text())
        self.assertTrue(saved['diagnostic_instrumented'])
        self.assertTrue(Path(saved['worker_file']).is_relative_to(source))

    def test_instrumented_results_and_profiles_are_excluded_from_clean_rankings(self):
        store = audit.Store(self.root / 'progress.sqlite3')
        self.addCleanup(store.connection.close)
        store.connection.execute('INSERT INTO revisions VALUES(?,?,?)', ('r', '{}', '{"heroes":[]}'))
        clean = store.add('r', 'full', 'clean', 'mixed-contact')
        traced = store.add('r', 'full', 'traced', 'mixed-contact')
        store.complete(clean, 'ok', {'median_ms': 10})
        store.complete(traced, 'ok', {'median_ms': 500, 'diagnostic_instrumented': True})
        summary = audit.write_report(self.root, store, 'r')
        self.assertEqual([r['id'] for r in summary['slow_full']], [clean])
        self.assertEqual(summary['diagnostic_instrumented_jobs'], 1)
        audit.schedule_profiles(store, 'r', 24)
        profiles = [r for r in store.rows('r') if r['kind'] == 'profile']
        self.assertEqual(len(profiles), 1)
        self.assertEqual(json.loads(profiles[0]['spec'])['original_job'], clean)

    def test_cpu_deltas_normalize_to_machine_and_do_not_mix_recycled_pids(self):
        old = [dict(pid=1, created_ticks=1, cpu_seconds=1), dict(pid=2, created_ticks=1, cpu_seconds=10)]
        new = [dict(pid=1, created_ticks=1, cpu_seconds=2), dict(pid=2, created_ticks=2, cpu_seconds=20)]
        rows = resources.top_cpu_processes(old, new, elapsed=2, cores=4)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['cpu_percent'], 12.5)

    def test_event_log_failure_latches_guard_without_skipping_owned_cleanup(self):
        recorder = resources.ResourceRecorder(self.root, {'debug_freeze': True}, {})
        with mock.patch.object(recorder.journal, 'write', side_effect=OSError('disk failed')):
            recorder.mark('cleanup.begin')
        self.assertEqual(recorder.trip_reason, 'resource_log_failed')
        self.assertEqual(recorder.operation, 'cleanup.begin')

    def test_process_born_in_window_is_ranked_without_historical_cpu(self):
        old = [dict(pid=1, created_ticks=1, cpu_seconds=10)]
        new = [dict(pid=1, created_ticks=21, cpu_seconds=.4),
               dict(pid=2, created_ticks=10, cpu_seconds=100)]
        rows = resources.top_cpu_processes(old, new, 2, 4, since_ticks=20)
        self.assertEqual([(r['pid'], r['cpu_percent']) for r in rows], [(1, 5.0)])

    def test_system_kernel_time_excludes_idle_and_matches_measurement_window(self):
        split = resources.cpu_usage([100, 200, 100], [160, 300, 150])
        self.assertEqual(split['cpu_percent'], 60)
        self.assertEqual(split['kernel_busy_percent'], 26.67)
        self.assertEqual(split['user_percent'], 33.33)
        self.assertEqual(resources.cpu_usage([100, 200, 100], [99, 300, 150]), {})

    @unittest.skipUnless(os.name == 'nt', 'Windows read-only process parent snapshot')
    def test_real_inventory_retains_own_parent_and_executable_name(self):
        rows = resources.process_inventory()
        row = next(r for r in rows if r['pid'] == os.getpid())
        self.assertGreater(row['parent_pid'], 0)
        self.assertTrue(row['name'].lower().endswith('.exe'))


if __name__ == '__main__':
    unittest.main()
