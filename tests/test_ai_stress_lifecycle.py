"""Short process-lifecycle regressions. No battle or game server is started."""
from contextlib import redirect_stdout
import io
import json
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


class DelayedExit:
    def __init__(self, may_exit=lambda: False):
        self.returncode = None
        self.killed = False
        self.may_exit = may_exit
        self.kills = 0
        self.waits = 0

    def poll(self):
        if self.killed and self.may_exit():
            self.returncode = -9
        return self.returncode

    def kill(self):
        self.killed = True
        self.kills += 1

    def wait(self, timeout):
        self.waits += 1
        raise subprocess.TimeoutExpired(['owned-test-worker'], timeout)


class WorkerLifecycleTests(unittest.TestCase):
    def setUp(self):
        resource_probe = mock.patch('wujiang.tools.ai_stress_resources.ResourceRecorder.sample',
            return_value={'system': {'available': False}, 'coordinator': {}, 'workers': []})
        resource_probe.start()
        self.addCleanup(resource_probe.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name)
        self.store = audit.Store(self.run / 'progress.sqlite3')
        self.addCleanup(self.store.connection.close)
        self.revision = 'lifecycle-test'
        self.config = dict(workers=2, hours=.001, job_seconds=.01, memory_mb=768,
            keep_inputs=1, max_jobs=None, scenarios=['mixed-contact'], seeds=[17], profile_top=0)
        self.store.connection.execute('INSERT INTO revisions VALUES(?,?,?)',
            (self.revision, json.dumps(self.config), json.dumps({'heroes': []})))
        self.store.connection.commit()

    def child(self, process, request=None, directory=None):
        return dict(process=process, log=io.StringIO(), directory=directory or self.run,
                    started=time.monotonic() - 1, progress_mtime=0, peak_rss=0,
                    job_object=False, request=request or {'kind': 'full'})

    def test_pending_exit_never_waits_or_repeatedly_kills_the_same_handle(self):
        process = DelayedExit()
        child = self.child(process)
        self.assertFalse(audit.stop_child(child))
        self.assertFalse(audit.stop_child(child))
        self.assertEqual(process.kills, 1)
        self.assertEqual(process.waits, 0)
        self.assertTrue(child['log'].closed)
        process.may_exit = lambda: True
        self.assertTrue(audit.stop_child(child))

    def test_exit_during_kill_does_not_abort_cleanup(self):
        process = DelayedExit()
        def exit_race():
            process.returncode = 0
            raise PermissionError('process already exiting')
        process.kill = exit_race
        child = self.child(process)
        self.assertTrue(audit.stop_child(child))
        self.assertIn('PermissionError', child['cleanup_errors'][0])
        self.assertTrue(child['log'].closed)

    def test_already_exited_process_needs_no_kill_or_wait(self):
        process = DelayedExit()
        process.returncode = 0
        self.assertTrue(audit.stop_child(self.child(process)))
        self.assertEqual((process.kills, process.waits), (0, 0))

    def test_late_exit_holds_one_slot_while_other_worker_finishes_more_tasks(self):
        # Keep the intentionally old worker expired, but do not make healthy
        # fake workers depend on fsync/Windows scheduling completing in10ms.
        config = self.config | {'job_seconds': .5}
        events, state = [], {'finished': 0}
        delayed = DelayedExit(lambda: state['finished'] >= 3)
        class Log(io.StringIO):
            def close(log):
                if not log.closed:
                    state['finished'] += 1
                super().close()
        def start(source, request, directory, group):
            directory.mkdir(parents=True)
            (directory / 'worker.log').write_text('', encoding='utf-8')
            events.append(request['hero'])
            if request['hero'] == 'a_delayed':
                process = delayed
            else:
                process = DelayedExit()
                process.returncode = 0
                audit.atomic_json(directory / 'result.json', {'status': 'ok', 'median_ms': 1})
            child = self.child(process, request, directory)
            if process is not delayed:
                child['started'] = time.monotonic()
                child['log'] = Log()
            return child
        for hero in ('a_delayed', 'b_good', 'c_good', 'd_good'):
            self.store.add(self.revision, 'full', hero, 'mixed-contact')
        self.store.connection.commit()
        with mock.patch.object(audit, 'start_child', side_effect=start), \
                mock.patch.object(audit, 'process_rss', return_value=0), redirect_stdout(io.StringIO()) as output:
            audit.execute(self.run, self.store, self.revision, self.run, config)
        rows = {r['hero']: r for r in self.store.rows(self.revision)}
        self.assertEqual(rows['a_delayed']['status'], 'timeout')
        self.assertEqual([rows[h]['status'] for h in ('b_good', 'c_good', 'd_good')], ['ok'] * 3)
        self.assertEqual(delayed.waits, 0)
        self.assertEqual(delayed.kills, 1)
        self.assertEqual(len(events), 4)
        self.assertIn('slot retained', output.getvalue())
        self.assertFalse(json.loads(rows['a_delayed']['result'])['worker_cleanup']['pending'])

    def test_all_stalled_workers_checkpoint_without_dispatching_extra_processes(self):
        delayed = DelayedExit()
        def start(source, request, directory, group):
            directory.mkdir(parents=True)
            (directory / 'worker.log').write_text('', encoding='utf-8')
            return self.child(delayed, request, directory)
        first = self.store.add(self.revision, 'full', 'a_delayed', 'mixed-contact')
        second = self.store.add(self.revision, 'full', 'z_pending', 'mixed-contact')
        self.store.connection.commit()
        group = SimpleNamespace(close=mock.Mock())
        with mock.patch.object(audit, 'start_child', side_effect=start) as starts, \
                mock.patch.object(audit, 'ChildGroup', return_value=group), \
                mock.patch.object(audit, 'process_rss', return_value=0), \
                mock.patch.object(audit, 'CLEANUP_GRACE_SECONDS', 0), redirect_stdout(io.StringIO()):
            code = audit.execute(self.run, self.store, self.revision, self.run, self.config | {'workers': 1})
        rows = {r['id']: r for r in self.store.rows(self.revision)}
        self.assertEqual(code, 2)
        self.assertEqual(starts.call_count, 1)
        self.assertEqual(rows[first]['status'], 'timeout')
        self.assertEqual(rows[second]['status'], 'pending')
        self.assertTrue(json.loads(rows[first]['result'])['worker_cleanup']['pending'])
        group.close.assert_called_once()
        self.assertTrue((self.run / 'report.md').is_file())

    def test_shutdown_commits_all_recovery_states_before_any_process_cleanup(self):
        keys = [self.store.add(self.revision, 'full', hero, 'mixed-contact')
                for hero in ('a', 'b', 'c')]
        self.store.connection.commit()
        for _ in keys:
            self.store.claim(self.revision)
        self.store.complete(keys[2], 'timeout', {'error': 'timeout'})
        active = {key: self.child(DelayedExit()) for key in keys}
        active[keys[2]]['terminal_saved'] = True
        def check_commit():
            states = {r['id']: r['status'] for r in self.store.rows(self.revision)}
            self.assertEqual([states[k] for k in keys], ['pending', 'pending', 'timeout'])
            self.assertFalse(self.store.connection.in_transaction)
        group = SimpleNamespace(close=mock.Mock(side_effect=check_commit))
        self.assertEqual(audit.shutdown_children(active, self.store, group), 3)
        group.close.assert_called_once()
        self.assertTrue(all(c['log'].closed for c in active.values()))
        self.assertEqual([c['process'].waits for c in active.values()], [1, 1, 1])

    def test_unexpected_error_keeps_recovery_and_does_not_claim_completion(self):
        key = self.store.add(self.revision, 'full', 'focus', 'mixed-contact')
        self.store.connection.commit()
        process = DelayedExit()
        def start(source, request, directory, group):
            directory.mkdir(parents=True)
            (directory / 'worker.log').write_text('', encoding='utf-8')
            return self.child(process, request, directory)
        group = SimpleNamespace(close=mock.Mock())
        with mock.patch.object(audit, 'start_child', side_effect=start), \
                mock.patch.object(audit, 'ChildGroup', return_value=group), \
                mock.patch.object(audit, 'process_rss', side_effect=RuntimeError('diagnostic failure')), \
                redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(RuntimeError, 'diagnostic failure'):
                audit.execute(self.run, self.store, self.revision, self.run, self.config)
        self.assertEqual(self.store.rows(self.revision)[0]['id'], key)
        self.assertEqual(self.store.rows(self.revision)[0]['status'], 'pending')
        self.assertIn('Stopped: coordinator_error', output.getvalue())
        self.assertNotIn('Stopped: complete', output.getvalue())
        group.close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
