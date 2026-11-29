"""Tiny private databases only; no game imports, workers, or server."""
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tools import ai_stress as audit
from wujiang.tools import ai_stress_review as review


class MechanismReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name)
        self.store = audit.Store(self.run / 'progress.sqlite3')
        self.addCleanup(self.store.connection.close)
        config = dict(workers=1, cpu_percent=5)
        self.store.connection.execute('INSERT INTO revisions VALUES(?,?,?)', ('r', json.dumps(config), '{}'))
        audit.atomic_json(self.run / 'run.json', {'revision': 'r'})
        self.inventory = self.store.add('r', 'inventory', 'future_hero')
        self.store.complete(self.inventory, 'ok', {'name': 'Future', 'skills': [{'code': 'future_skill'}]})
        self.key = self.store.add('r', 'skill', 'future_hero', 'electronic-equipped', skill='future_skill')
        self.store.connection.commit()

    def test_pending_is_not_analyzed_as_success_and_future_skill_is_discovered(self):
        before = self.store.rows('r')
        result = review.review(self.run)
        self.assertEqual(result['awaiting_result'], 1)
        self.assertEqual(result['declared_skills'], 1)
        self.assertEqual(result['declared_skills_measured'], 0)
        self.assertEqual(self.store.rows('r'), before)
        self.assertEqual(result['delta'], {'new_task': 2})
        with (self.run / 'mechanism-review' / result['wave'] / 'skill-progress.csv').open(encoding='utf-8-sig') as stream:
            skill = next(csv.DictReader(stream))
        self.assertEqual(json.loads(skill['scenario_progress']), {'electronic-equipped': {'pending': 1}})

    def test_next_wave_only_adds_new_results_and_repeat_is_idempotent(self):
        review.review(self.run)
        self.store.complete(self.key, 'ok', dict(candidate_count=1, measured_scope='full_candidate_pipeline',
            median_ms=3, prediction_statistics={'direct_component_snapshots': 400}))
        merged = review.review(self.run)
        self.assertEqual(merged['delta'], {'unchanged': 1, 'new_result': 1})
        self.assertEqual(merged['declared_skills_measured'], 1)
        repeated = review.review(self.run)
        self.assertEqual(repeated['delta'], {'unchanged': 2})
        self.assertEqual(repeated['state_digest'], merged['state_digest'])
        self.assertEqual(repeated['categories']['component_queries']['jobs'], 1)

    def test_corrupt_previous_ledger_cannot_become_merge_baseline(self):
        first = review.review(self.run)
        ledger = self.run / 'mechanism-review' / first['wave'] / 'ledger.jsonl'
        ledger.write_text('')
        with self.assertRaisesRegex(RuntimeError, 'checksum mismatch'):
            review.review(self.run)

    def test_debug_timing_and_profile_duplicates_do_not_inflate_work_counters(self):
        payload = dict(candidate_count=1, measured_scope='full_candidate_pipeline', median_ms=1,
                       diagnostic_instrumented=True, prediction_statistics={'direct_numeric_queries': 500})
        self.store.complete(self.key, 'ok', payload)
        profile = self.store.add('r', 'profile', 'future_hero', 'electronic-equipped',
            skill='future_skill', original_job=self.key, original_kind='skill')
        self.store.complete(profile, 'ok', payload | {'profile': {'self_top': [], 'cumulative_top': []}})
        result = review.review(self.run)
        self.assertNotIn('direct_numeric_queries', result['counters'])
        self.assertTrue(all(c['timed'] == 0 for c in result['contexts'].values()))
        group = result['categories']['component_queries']
        self.assertEqual((group['jobs'], group['logical_request_count']), (2, 1))

    def test_copied_dependency_and_fixture_errors_have_separate_mechanism_groups(self):
        row = {'status': 'error', 'error': 'StopIteration'}
        tags = review.classify(row, {'traceback': 'mimic copied.can_use _form_trait'})
        self.assertEqual(tags, ['copied_dependency'])
        tags = review.classify({'status': 'error', 'error': 'AttributeError'},
                               {'traceback': 'future copy_skill owner.required_component'})
        self.assertEqual(tags, ['copied_dependency'])
        tags = review.classify({'status': 'error', 'error': 'ActionError'},
                               {'traceback': 'on_enter_battle add_unit'})
        self.assertEqual(tags, ['fixture_occupancy'])

    def test_source_and_diagnostic_contexts_do_not_merge(self):
        config = {'old': {'workers': 4}, 'new': {'workers': 1, 'cpu_percent': 5}}
        old = review.source_context('new', {'carried_from': {'revision': 'old'}}, config)
        new = review.source_context('new', {'diagnostic_instrumented': True}, config)
        self.assertEqual((old['workers'], old['cpu_percent'], old['diagnostic']), (4, None, False))
        self.assertEqual((new['workers'], new['cpu_percent'], new['diagnostic']), (1, 5, True))

    def test_provenance_migration_matches_old_tasks_without_inventing_new_work(self):
        review.review(self.run)
        self.store.connection.execute('INSERT INTO revisions VALUES(?,?,?)', ('r2', '{"workers":4}', '{}'))
        self.store.connection.execute('CREATE TABLE job_origins(id TEXT PRIMARY KEY, previous_id TEXT)')
        inventory = self.store.add('r2', 'inventory', 'future_hero')
        pending = self.store.add('r2', 'skill', 'future_hero', 'electronic-equipped', skill='future_skill')
        for new, old in ((inventory, self.inventory), (pending, self.key)):
            self.store.connection.execute('INSERT INTO job_origins VALUES(?,?)', (new, old))
        self.store.complete(inventory, 'carried', {'name': 'Future', 'skills': [{'code': 'future_skill'}],
                                                'carried_from': {'revision': 'r', 'job': self.inventory}})
        audit.atomic_json(self.run / 'run.json', {'revision': 'r2'})
        result = review.review(self.run)
        self.assertEqual(result['delta'].get('new_task', 0), 0)
        self.assertEqual(result['removed_logical_tasks'], 0)
        self.assertEqual(result['total'], 2)

    def test_interrupted_or_changed_snapshot_does_not_replace_completed_baseline(self):
        review.review(self.run)
        latest = self.run / 'mechanism-review/latest.json'
        saved = latest.read_bytes()
        original = Path.read_bytes
        calls = [0]
        def read(path):
            if path == self.run / 'run.json':
                calls[0] += 1
                if calls[0] == 2:
                    return b'{"revision":"different"}'
            return original(path)
        with mock.patch.object(Path, 'read_bytes', read), \
                self.assertRaisesRegex(RuntimeError, 'metadata changed'):
            review.review(self.run)
        self.assertEqual(latest.read_bytes(), saved)


if __name__ == '__main__':
    unittest.main()
