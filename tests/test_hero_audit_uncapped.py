"""Fake-worker acceptance for uncapped audit leases and bounded receipt reuse."""

import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import audit_hero_case as audit


class UncappedLeaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.context = dict(validity='runtime', source_sha256='source', tests={}, machine={'os': 'fake'})
        self.case = dict(hero='probe', kind='rule_case', case_id='real-action', expected='expected')
        self.clock = 100.0
        self.enterContext(patch.object(audit.time, 'monotonic', lambda: self.clock))
        self.enterContext(patch.object(audit, 'archive_test'))
        self.enterContext(patch.object(audit, 'eligible', lambda context, *args, **kwargs: (context['validity'],)))

    def seed(self, used):
        path, state = audit.state_for(self.root, 'probe')
        state['used_seconds'] = used
        audit.atomic_json(path, state)
        return path

    def assert_no_nonfinite_json(self, path):
        self.assertNotIn('Infinity', path.read_text(encoding='utf-8'))
        self.assertNotIn('NaN', path.read_text(encoding='utf-8'))

    def test_no_deadline_and_legacy_success_is_reused(self):
        checkpoint = self.seed(55)

        def bounded(request, directory, deadline):
            self.assertEqual(request['timeout'], 5)
            self.assertFalse(math.isinf(deadline))
            self.clock += 2
            return {'status': 'ok'}

        with patch.object(audit, 'run_one', bounded):
            old = audit.dispatch(self.root, self.case, self.context)

        def uncapped(request, directory, deadline):
            self.assertIsNone(request['timeout'])
            self.assertIs(request['uncapped_time'], True)
            self.assertEqual(deadline, math.inf)
            self.clock += 70
            return {'status': 'ok'}

        with patch.object(audit, 'run_one', side_effect=AssertionError('cached receipt must be reused')):
            self.assertEqual(audit.dispatch(self.root, self.case, self.context, uncapped_time=True),
                             dict(status='skipped', previous='ok', directory=old['directory']))
        with patch.object(audit, 'run_one', uncapped):
            new = audit.dispatch(self.root, self.case | {'case_id': 'new'}, self.context,
                                 batch_deadline=self.clock, uncapped_time=True)
        self.assertIsNone(new['grant_seconds'])
        self.assertEqual(new['used_seconds'], 127)
        state = audit.state_for(self.root, 'probe')[1]
        self.assertEqual(audit.hero_budget_seconds(state), math.inf)
        self.assertEqual(audit.hero_budget_seconds(state, bounded=True), 60)
        self.assertEqual(audit.dispatch(self.root, self.case | {'case_id': 'bounded'}, self.context),
                         dict(status='budget_exhausted'))
        self.assert_no_nonfinite_json(checkpoint)
        self.assert_no_nonfinite_json(self.root / new['directory'] / 'audit.json')

    def test_interrupted_worker_keeps_the_observed_lower_bound(self):
        checkpoint = self.seed(60)

        def interrupted(request, directory, deadline):
            audit.atomic_json(directory / 'progress.json', {'phase': 'skill.candidates', 'monotonic': 104.25})
            raise SystemExit(2)

        with patch.object(audit, 'run_one', interrupted), self.assertRaises(SystemExit):
            audit.dispatch(self.root, self.case, self.context, uncapped_time=True)
        self.clock = 900
        _, state = audit.state_for(self.root, 'probe')
        self.assertEqual(state['used_seconds'], 64.25)
        self.assertIsNone(state['active'])
        attempt = state['attempts'][0]
        self.assertEqual((attempt['status'], attempt['elapsed_seconds'], attempt['phase']['phase']),
                         ('interrupted', 4.25, 'skill.candidates'))
        self.assertTrue(attempt['elapsed_is_lower_bound'])
        self.assert_no_nonfinite_json(checkpoint)
        with patch.object(audit, 'run_one', return_value={'status': 'ok'}) as worker:
            held = audit.dispatch(self.root, self.case, self.context, uncapped_time=True)
            self.assertEqual(held['status'], 'retry_held')
            recovered = audit.dispatch(self.root, self.case, self.context, uncapped_time=True,
                                       retry_reason='Resume after the process exited')
            self.assertEqual(recovered['status'], 'ok')
            retry = audit.state_for(self.root, 'probe')[1]['attempts'][-1]
            self.assertEqual((retry['retry_of'], retry['retry_kind']),
                             (attempt['directory'], 'interruption_recovery'))
            again = audit.dispatch(self.root, self.case, self.context, uncapped_time=True,
                                   retry_reason='Resume after the process exited')
            self.assertEqual(again['status'], 'skipped')
            worker.assert_called_once()

    def test_legacy_budget_truncated_timing_retry_is_one_time_and_explicit(self):
        path = self.seed(59)
        timing = dict(kind='skill', hero='probe', skill='focus', original_input_sha256='same-board', sample_number=1)
        with patch.object(audit, 'run_one', return_value={'status': 'timeout'}):
            first = audit.dispatch(self.root, timing, self.context)
        self.assertEqual(first['grant_seconds'], 1)
        state = json.loads(path.read_text(encoding='utf-8'))
        state['attempts'][0].pop('requested_seconds')
        audit.atomic_json(path, state)
        with patch.object(audit, 'run_one', return_value={'status': 'error'}) as worker:
            self.assertEqual(audit.dispatch(self.root, timing, self.context, uncapped_time=True)['status'], 'retry_held')
            second = audit.dispatch(self.root, timing, self.context, uncapped_time=True, retry_reason='Budget clipped the lease')
            self.assertEqual(second['status'], 'error')
            retry = audit.state_for(self.root, 'probe')[1]['attempts'][-1]
            self.assertEqual((retry['retry_of'], retry['retry_kind']), (first['directory'], 'budget_truncation'))
            audit.dispatch(self.root, timing, self.context, uncapped_time=True, retry_reason='Budget clipped the lease')
            worker.assert_called_once()

    def test_explicit_short_timeout_is_not_a_budget_truncation(self):
        self.seed(59)
        timing = dict(kind='skill', hero='probe', skill='focus', original_input_sha256='board', timeout=1)
        with patch.object(audit, 'run_one', return_value={'status': 'timeout'}):
            audit.dispatch(self.root, timing, self.context)
        with patch.object(audit, 'run_one', side_effect=AssertionError('case must be held')):
            result = audit.dispatch(self.root, {k: v for k, v in timing.items() if k != 'timeout'},
                                    self.context, uncapped_time=True, retry_reason='Ask to try again')
        self.assertEqual(result['status'], 'retry_held')

    def test_corrected_fixture_can_follow_the_prior_bounded_retry(self):
        self.case['test'] = 'test_hero_audit_uncapped.Probe.rule'
        test_file = 'tests/test_hero_audit_uncapped.py'

        def context(digest):
            return self.context | {'tests': {test_file: digest}}

        with patch.object(audit, 'run_one', return_value={'status': 'timeout'}):
            first = audit.dispatch(self.root, self.case, context('large'))
        with patch.object(audit, 'run_one', return_value={'status': 'mismatch'}):
            second = audit.dispatch(self.root, self.case, context('compact'), retry_reason='Reduce the legal landing area')
        self.assertEqual(second['status'], 'mismatch')
        with patch.object(audit, 'same_test', return_value=False), patch.object(
                audit, 'run_one', return_value={'status': 'ok'}) as worker:
            corrected = audit.dispatch(self.root, self.case, context('fixed'), uncapped_time=True,
                                       retry_reason='Keep both targets reachable only by the intended action')
        self.assertEqual(corrected['status'], 'ok')
        retry = audit.state_for(self.root, 'probe')[1]['attempts'][-1]
        self.assertEqual((retry['retry_of'], retry['retry_kind']), (first['directory'], 'fixture_correction'))
        worker.assert_called_once()
