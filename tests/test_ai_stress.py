"""Short coordinator tests; never launch the full roster or a game server."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tools import ai_stress as audit


class DurablePressureAuditTests(unittest.TestCase):
    def setUp(self):
        resource_probe = mock.patch('wujiang.tools.ai_stress_resources.ResourceRecorder.sample',
            return_value={'system': {'available': False}, 'coordinator': {}, 'workers': []})
        resource_probe.start()
        self.addCleanup(resource_probe.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name).resolve()
        self.store = audit.Store(self.run / 'progress.sqlite3')
        self.addCleanup(self.store.connection.close)
        self.revision = 'test-revision'
        self.config = dict(workers=1, hours=.001, job_seconds=.3, memory_mb=768,
            keep_inputs=1, max_jobs=None, scenarios=['mixed-contact'], seeds=[17], profile_top=0)
        self.store.connection.execute('INSERT INTO revisions VALUES(?,?,?)',
            (self.revision, json.dumps(self.config), json.dumps({'heroes': ['future']})))
        self.store.connection.commit()

    def test_committed_success_is_not_repeated_after_crash_recovery(self):
        done = self.store.add(self.revision, 'full', 'done', 'mixed-contact')
        interrupted = self.store.add(self.revision, 'skill', 'interrupted', 'mixed-contact', skill='future_skill')
        self.store.connection.commit()
        self.store.complete(done, 'ok', {'median_ms': 12})
        row = self.store.claim(self.revision)
        self.assertEqual(row['id'], interrupted)
        self.store.connection.execute('UPDATE jobs SET progress=? WHERE id=?',
            (json.dumps({'phase': 'trace.score', 'active_skill': 'future_skill'}), interrupted))
        self.store.connection.commit()
        recovered = self.store.recover(self.revision)
        self.assertEqual([r['id'] for r in recovered], [interrupted])
        self.assertIn('future_skill', recovered[0]['progress'])
        again = self.store.claim(self.revision)
        self.assertEqual(again['attempt'], 2)
        self.assertEqual(self.store.connection.execute('SELECT status FROM jobs WHERE id=?', (done,)).fetchone()[0], 'ok')

    def test_discovered_future_skills_and_followups_are_idempotently_scheduled(self):
        skills = [{'code': 'future_active', 'timing': 'active'}, {'code': 'future_passive', 'timing': 'passive'}]
        for _ in range(2):
            audit.expand_skills(self.store, self.revision, 'future', skills,
                                ['mixed-contact', 'mixed-reaction'], 17)
        rows = self.store.rows(self.revision)
        self.assertEqual(len(rows), 4)
        self.assertEqual({(r['kind'], r['skill'], r['scenario']) for r in rows},
            {('skill', 'future_active', 'mixed-contact'), ('after_skill', 'future_active', 'mixed-contact'),
             ('skill', 'future_passive', 'mixed-reaction'), ('skill', 'future_passive', 'mixed-contact')})

    def test_different_source_revision_keeps_separate_completed_results(self):
        a = self.store.add(self.revision, 'full', 'hero', 'mixed-contact')
        b = self.store.add('new-source', 'full', 'hero', 'mixed-contact')
        self.store.complete(a, 'ok', {'median_ms': 1})
        self.assertNotEqual(a, b)
        self.assertEqual(self.store.rows('new-source')[0]['status'], 'pending')

    def test_preview_only_cost_is_visible_without_claiming_legal_coverage(self):
        key = self.store.add(self.revision, 'skill', 'hero', 'mixed-contact', skill='expensive_preview')
        self.store.complete(key, 'blocked', {'median_ms': 350, 'candidate_count': 0,
            'measured_scope': 'availability_and_preview_only', 'reason': 'no mana'})
        summary = audit.write_report(self.run, self.store, self.revision)
        self.assertEqual(summary['slow_skills'][0]['median_ms'], 350)
        self.assertEqual(summary['blocked_count'], 1)
        self.assertIn('availability_and_preview_only', (self.run / 'report.md').read_text(encoding='utf-8'))

    def test_profile_targets_are_distinct_and_do_not_reschedule_completed_profiles(self):
        for kind in ('full', 'skill', 'after_skill'):
            for seed in (17, 53):
                key = self.store.add(self.revision, kind, 'hero', 'mixed-contact', seed, 'skill' if kind != 'full' else '')
                self.store.complete(key, 'ok', {'median_ms': seed})
        audit.schedule_profiles(self.store, self.revision, 3)
        profiles = [r for r in self.store.rows(self.revision) if r['kind'] == 'profile']
        self.assertEqual(len(profiles), 3)
        for row in profiles:
            self.store.complete(row['id'], 'ok', {'median_ms': 1})
        audit.schedule_profiles(self.store, self.revision, 3)
        self.assertEqual(len([r for r in self.store.rows(self.revision) if r['kind'] == 'profile']), 3)

    def test_atomic_checkpoint_and_process_lock(self):
        path = self.run / 'progress.json'
        audit.atomic_json(path, {'phase': 'first'})
        audit.atomic_json(path, {'phase': 'second'})
        self.assertEqual(audit.read_json(path)['phase'], 'second')
        self.assertFalse(path.with_suffix('.json.tmp').exists())
        with audit.RunLock(self.run / 'run.lock'):
            with self.assertRaises(RuntimeError):
                with audit.RunLock(self.run / 'run.lock'):
                    pass

    @unittest.skipUnless(os.name == 'nt', 'Windows checkpoint mutex')
    def test_checkpoint_writer_waits_until_coordinator_closes_reader(self):
        import threading
        path = self.run / 'progress.json'
        audit.atomic_json(path, {'phase': 'old'})
        started, finished = threading.Event(), threading.Event()
        errors = []
        def publish():
            started.set()
            try:
                audit.atomic_json(path, {'phase': 'new'})
            except BaseException as exc:
                errors.append(exc)
            finally:
                finished.set()
        with audit._json_checkpoint_lock(path):
            with path.open('r', encoding='utf-8') as reader:
                worker = threading.Thread(target=publish)
                worker.start()
                self.assertTrue(started.wait(1))
                self.assertFalse(finished.wait(.02))
                self.assertEqual(json.load(reader), {'phase': 'old'})
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(audit.read_json(path), {'phase': 'new'})

    def test_checkpoint_retries_a_transient_windows_sharing_failure(self):
        path = self.run / 'progress.json'
        replace = os.replace
        denied = PermissionError('file is being read')
        denied.winerror = 5
        calls = []
        def briefly_locked(source, destination):
            calls.append(destination)
            if len(calls) <= 2:
                raise denied
            return replace(source, destination)
        with mock.patch.object(audit.os, 'replace', side_effect=briefly_locked), \
                mock.patch.object(audit.time, 'sleep') as sleep:
            audit.atomic_json(path, {'phase': 'saved'})
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(audit.read_json(path), {'phase': 'saved'})

    def test_checkpoint_polling_does_not_break_an_independent_writer(self):
        import time
        path = self.run / 'progress.json'
        audit.atomic_json(path, {'sample': -1})
        code = (
            "import sys;sys.path.insert(0,sys.argv[2]);"
            "from wujiang.tools.ai_stress import atomic_json;"
            "[atomic_json(sys.argv[1],{'sample':i}) for i in range(100)]"
        )
        child = subprocess.Popen([sys.executable, '-c', code, str(path), str(audit.ROOT / 'src')],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        reads = 0
        try:
            deadline = time.monotonic() + 4
            while child.poll() is None and time.monotonic() < deadline:
                self.assertIn('sample', audit.read_json(path, {}))
                reads += 1
            stdout, stderr = child.communicate(timeout=1)
            self.assertEqual(child.returncode, 0, (stdout, stderr))
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate(timeout=1)
        self.assertGreater(reads, 0)
        self.assertEqual(audit.read_json(path), {'sample': 99})

    def test_checkpoint_persistent_failure_is_bounded_and_preserves_previous_file(self):
        path = self.run / 'progress.json'
        audit.atomic_json(path, {'phase': 'saved'})
        denied = PermissionError('file remains locked')
        denied.winerror = 32
        with mock.patch.object(audit.os, 'replace', side_effect=denied) as replace, \
                mock.patch.object(audit.time, 'sleep') as sleep:
            with self.assertRaises(PermissionError):
                audit.atomic_json(path, {'phase': 'uncommitted'})
        self.assertEqual(replace.call_count, 10)
        self.assertEqual(sleep.call_count, 9)
        self.assertEqual(audit.read_json(path), {'phase': 'saved'})

    def test_checkpoint_does_not_retry_unrelated_permission_errors(self):
        path = self.run / 'progress.json'
        with mock.patch.object(audit.os, 'replace', side_effect=PermissionError('denied')) as replace, \
                mock.patch.object(audit.time, 'sleep') as sleep:
            with self.assertRaises(PermissionError):
                audit.atomic_json(path, {})
        self.assertEqual(replace.call_count, 1)
        sleep.assert_not_called()

    def test_freeze_rejects_concurrent_source_changes(self):
        source = self.run / 'project'
        (source / 'src').mkdir(parents=True)
        path = source / 'src/subject.py'
        path.write_text('VALUE=1\n', encoding='utf-8')
        identity, hashes = audit.source_identity(source)
        path.write_text('VALUE=2\n', encoding='utf-8')
        with self.assertRaises(RuntimeError):
            audit.freeze_source(source, self.run / 'frozen', identity, hashes, [])

    def test_catalog_follows_future_public_registration_without_constructing_roster(self):
        from types import ModuleType
        from wujiang.tools.ai_stress_fixtures import catalog
        registry = ModuleType('wujiang.tactical.heroes.registry')
        def forbidden(*args):
            raise AssertionError('Catalog must not instantiate every hero')
        registry.HERO_REGISTRY = {key: forbidden for key in ('bard', 'excel_r900', 'excel_r901', 'strategy_new')}
        registry.IMPLEMENTED_EXCEL_HERO_CODES = {'excel_r900'}
        specs = ModuleType('wujiang.tactical.heroes.excel_roster_data')
        specs.EXCEL_HERO_SPECS = []
        build = ModuleType('wujiang.platform.ai_build')
        build.build_info = lambda: {'features': {}}
        with mock.patch.dict(sys.modules, {m.__name__: m for m in (registry, specs, build)}):
            self.assertEqual(catalog()['heroes'], ['bard', 'excel_r900'])
            registry.IMPLEMENTED_EXCEL_HERO_CODES.add('excel_r901')
            self.assertIn('excel_r901', catalog()['heroes'])

    def fake_start(self, source, request, directory, group):
        directory.mkdir(parents=True, exist_ok=True)
        code = "import json,pathlib,time; d=pathlib.Path(" + repr(str(directory)) + "); "
        code += "(d/'progress.json').write_text(json.dumps({'phase':'score','active_skill':'slow_skill'})); "
        code += "time.sleep(10)" if request['hero'] == 'a_slow' else "(d/'result.json').write_text(json.dumps({'status':'ok','median_ms':12.5}))"
        log = (directory / 'worker.log').open('wb')
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        p = subprocess.Popen([sys.executable, '-c', code], stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
        group.assign(p)
        import time
        return dict(process=p, log=log, directory=directory, started=time.monotonic(), progress_mtime=0,
                    peak_rss=0, job_object=False, request=request)

    def test_timeout_records_last_skill_and_continues_to_other_hero(self):
        slow = self.store.add(self.revision, 'full', 'a_slow', 'mixed-contact')
        good = self.store.add(self.revision, 'full', 'z_good', 'mixed-contact')
        self.store.connection.commit()
        with mock.patch.object(audit, 'start_child', self.fake_start), redirect_stdout(io.StringIO()):
            audit.execute(self.run, self.store, self.revision, self.run, self.config)
        rows = {r['id']: r for r in self.store.rows(self.revision)}
        self.assertEqual(rows[slow]['status'], 'timeout')
        self.assertIn('slow_skill', rows[slow]['progress'])
        self.assertEqual(rows[good]['status'], 'ok')
        self.assertTrue((self.run / 'summary.json').is_file())

    def test_interrupt_requeues_only_our_inflight_work(self):
        key = self.store.add(self.revision, 'full', 'a_slow', 'mixed-contact')
        self.store.connection.commit()
        with mock.patch.object(audit, 'start_child', self.fake_start), mock.patch.object(audit.time, 'sleep', side_effect=KeyboardInterrupt), redirect_stdout(io.StringIO()):
            code = audit.execute(self.run, self.store, self.revision, self.run, self.config)
        self.assertEqual(code, 130)
        self.assertEqual(self.store.rows(self.revision)[0]['status'], 'pending')
        self.assertEqual(self.store.rows(self.revision)[0]['id'], key)

    def test_retention_never_deletes_outside_its_artifact_directory(self):
        outside = self.run / 'important'
        outside.mkdir(); (outside / 'input.pkl.gz').write_bytes(b'keep')
        key = self.store.add(self.revision, 'full', 'hero', 'mixed-contact')
        self.store.complete(key, 'ok', {'median_ms': 1, 'artifact': 'important'})
        audit.prune_inputs(self.run, self.store, self.revision, 0)
        self.assertEqual((outside / 'input.pkl.gz').read_bytes(), b'keep')

    def test_resume_uses_the_original_snapshot_without_hashing_changed_live_code(self):
        from argparse import Namespace
        source = self.run / 's' / self.revision
        source.mkdir(parents=True)
        audit.atomic_json(source / 'stress-source.json', {'identity': 'old', 'files': {}})
        audit.atomic_json(self.run / 'run.json', {'revision': self.revision, 'config': self.config})
        self.store.add(self.revision, 'full', 'future', 'mixed-contact')
        self.store.connection.commit()
        args = Namespace(new=False, refresh=False, heroes=None, scenarios='mixed-contact', seeds='17',
            units=32, samples=3, workers=4, hours=8, job_seconds=45, memory_mb=768, keep_inputs=128,
            profile_top=24, max_jobs=None, no_latest=True, retry_failed=False)
        with mock.patch.object(audit, 'execute', return_value=0) as execute, mock.patch.object(audit, 'source_identity', side_effect=AssertionError('must not read new source')), redirect_stdout(io.StringIO()):
            self.assertEqual(audit.resume_frozen(self.run, self.store, args, set()), 0)
        self.assertEqual(execute.call_args.args[3], source)
        self.assertEqual(execute.call_args.args[4]['workers'], 1)

    def test_four_workers_finish_distinct_jobs_without_duplicate_claims(self):
        for index in range(6):
            self.store.add(self.revision, 'full', f'good_{index}', 'mixed-contact')
        self.store.connection.commit()
        config = self.config | {'workers': 4, 'job_seconds': 2}
        with mock.patch.object(audit, 'start_child', self.fake_start), redirect_stdout(io.StringIO()):
            audit.execute(self.run, self.store, self.revision, self.run, config)
        rows = self.store.rows(self.revision)
        self.assertEqual([r['status'] for r in rows], ['ok'] * 6)
        self.assertEqual([r['attempt'] for r in rows], [1] * 6)

    def test_catalog_native_crash_has_one_recorded_retry(self):
        from types import SimpleNamespace
        attempts = []
        def start(source, request, directory, group):
            directory.mkdir(parents=True)
            attempts.append(directory)
            if len(attempts) == 2:
                audit.atomic_json(directory / 'result.json', {'status': 'ok', 'heroes': ['future']})
            process = SimpleNamespace(returncode=3221225477 if len(attempts) == 1 else 0, wait=lambda **kwargs: None)
            return {'process': process, 'log': (directory / 'worker.log').open('wb')}
        with mock.patch.object(audit, 'start_child', start), redirect_stdout(io.StringIO()):
            result = audit.bootstrap_catalog(self.run, self.run / 'catalog')
        self.assertEqual(len(attempts), 2)
        self.assertEqual(result['startup_failures'][0]['exit'], 3221225477)
        self.assertTrue((attempts[0] / 'failure.json').is_file())


class PublicSkillEntryParityTests(unittest.TestCase):
    def test_isolated_entries_match_official_entries_including_passive_preview(self):
        from wujiang.tactical.engine import core
        from wujiang.tactical.heroes.registry import create_hero
        from wujiang.tools.ai_stress_fixtures import isolated_skill_action
        battle = core.Battle(width=10, height=10)
        actor, enemy = create_hero('bard', 1), create_hero('elite_soldier', 2)
        battle.add_unit(actor, core.Position(3, 3)); battle.add_unit(enemy, core.Position(4, 3))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id]); battle.start_battle()
        official = {r['code']: r for r in battle.action_snapshot_for(actor)['actions'] if r['kind'] == 'skill'}
        for skill in actor.action_skills():
            with self.subTest(skill=skill.code):
                actual, _ = isolated_skill_action(battle, actor, skill)
                self.assertEqual(actual, official[skill.code])

    def test_passive_turn_preview_does_not_add_an_extra_can_use_call(self):
        from wujiang.tactical.engine import core
        from wujiang.tactical.heroes.registry import create_hero
        from wujiang.tools.ai_stress_fixtures import isolated_skill_action
        battle = core.Battle(width=10, height=10)
        actor = create_hero('bard', 1)
        battle.add_unit(actor, core.Position(3, 3))
        skill = next(s for s in actor.action_skills() if s.timing == 'passive')
        with mock.patch.object(skill, 'can_use', side_effect=AssertionError('Official turn entry does not call this for passives')):
            entry, reason = isolated_skill_action(battle, actor, skill)
        self.assertFalse(entry['available'])


if __name__ == '__main__':
    unittest.main()
