"""Bounded regression cases for the pressure tool; no roster run or server."""
import json
import io
from contextlib import redirect_stdout
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tools import ai_stress as audit
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress_repair import seed_repair, archive_report, effective_coverage


class SnapshotRepairTests(unittest.TestCase):
    def test_local_factories_roundtrip_with_shared_and_recursive_closures(self):
        shared = [3]
        factory = lambda value=2: shared[0] + value
        def recursive(value):
            return recursive(value - 1) if value else factory()
        copied, values, recurse = snapshots.loads(snapshots.dumps((factory, shared, recursive)))
        values[0] = 7
        self.assertEqual(copied(), 9)
        self.assertEqual(recurse(2), 9)
        self.assertEqual(shared, [3])

    def test_equal_immutable_alias_change_is_not_a_battle_mutation(self):
        text = 'state-witness-' * 7
        before = {'a': text, 'b': text}
        after = {'a': text, 'b': text.encode().decode()}
        self.assertNotEqual(snapshots.dumps(before), snapshots.dumps(after))
        self.assertEqual(snapshots.state_differences(before, after), [])

    def test_real_values_dictionary_order_and_mutable_aliases_are_checked(self):
        class SlotBox:
            __slots__ = ('value',)
            def __init__(self):
                self.value = 1
        shared = []
        box = SlotBox()
        for before, after in (({'a': 1}, {'a': 2}),
                              ({'a': 1, 'b': 2}, {'b': 2, 'a': 1}),
                              ([shared, shared], [[], []]),
                              ([[], []], [shared, shared]),
                              ([box, box], [SlotBox(), SlotBox()]),
                              (-0.0, 0.0)):
            with self.subTest(before=before, after=after):
                self.assertTrue(snapshots.state_differences(before, after))

    def test_closure_state_mutation_is_detected(self):
        state = [1]
        function = lambda: state[0]
        original = snapshots.loads(snapshots.dumps(function))
        state.append(2)
        self.assertTrue(snapshots.state_differences(original, function))

    def test_actual_ritual_factories_survive_diagnostic_capture(self):
        from wujiang.tactical.heroes.registry import create_hero
        actor = create_hero('excel_r122', 1)
        clone = snapshots.loads(snapshots.dumps(actor))
        self.assertEqual([s.code for s in clone.skills], [s.code for s in actor.skills])
        # Unit.__setstate__ also migrates old missing history fields. Witness
        # comparisons start after loading, as the real worker does.
        self.assertEqual(snapshots.state_differences(clone, snapshots.loads(snapshots.dumps(clone))), [])


class GapPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name)
        self.store = audit.Store(self.run / 'progress.sqlite3')
        self.addCleanup(self.store.connection.close)
        self.config = dict(schema=1, heroes=['hero'], seeds=[17], scenarios=['mixed-contact'],
            units=32, samples=3, workers=4, hours=8, job_seconds=45, memory_mb=768,
            keep_inputs=128, profile_top=24, max_jobs=None)
        self.catalog = {'heroes': ['hero']}
        for revision in ('old', 'fixed'):
            self.store.connection.execute('INSERT INTO revisions VALUES(?,?,?)',
                (revision, json.dumps(self.config), json.dumps(self.catalog)))
        self.inventory = self.store.add('old', 'inventory', 'hero')
        self.full = self.store.add('old', 'full', 'hero', 'mixed-contact')
        self.good = self.store.add('old', 'skill', 'hero', 'mixed-contact', skill='good')
        self.bad = self.store.add('old', 'skill', 'hero', 'mixed-contact', skill='bad')
        self.profile = self.store.add('old', 'profile', 'hero', 'mixed-contact',
                                     original_job=self.full, original_kind='full')
        self.store.complete(self.inventory, 'ok', {'name': 'Hero', 'skills': [{'code': 'good'}, {'code': 'bad'}]})
        self.store.complete(self.full, 'ok', {'median_ms': 99999, 'artifact': 'artifacts/old'})
        self.store.complete(self.good, 'ok', {'candidate_count': 1, 'measured_scope': 'full_candidate_pipeline'})
        self.store.complete(self.bad, 'blocked', {'reason': 'no legal target'})
        self.store.complete(self.profile, 'error', {})

    def test_gap_plan_carries_successes_and_only_claims_missing_work(self):
        previous = self.store.rows('old')
        plan = seed_repair(self.store, 'old', 'fixed', self.config, self.catalog)
        self.assertEqual((plan['carried'], plan['retrying']), (3, 2))
        self.assertEqual(self.store.rows('old'), previous)
        rows = self.store.rows('fixed')
        self.assertEqual(len(rows), 5)
        self.assertEqual(sum(r['status'] == 'carried' for r in rows), 3)
        claimed = self.store.claim('fixed')
        self.assertEqual((claimed['kind'], claimed['skill']), ('skill', 'bad'))
        self.assertEqual(effective_coverage(rows)['measured_declared_skills'], 1)

    def test_dependencies_are_remapped_and_insertion_is_idempotent(self):
        seed_repair(self.store, 'old', 'fixed', self.config, self.catalog)
        seed_repair(self.store, 'old', 'fixed', self.config, self.catalog)
        rows = self.store.rows('fixed')
        full = next(r for r in rows if r['kind'] == 'full')
        profile = next(r for r in rows if r['kind'] == 'profile')
        self.assertEqual(json.loads(profile['spec'])['original_job'], full['id'])
        self.assertEqual(len(rows), 5)
        self.assertNotEqual(full['id'], self.full)

    def test_carried_timings_are_excluded_from_current_performance_tables(self):
        seed_repair(self.store, 'old', 'fixed', self.config, self.catalog)
        summary = audit.write_report(self.run, self.store, 'fixed')
        self.assertEqual(summary['slow_full'], [])
        self.assertEqual(summary['counts']['carried'], 3)
        self.assertEqual(summary['effective_coverage']['full_decision_heroes'], 1)
        coverage = audit.read_json(self.run / 'coverage.json')
        self.assertIn('carried_from', coverage['inventory'][0])

    def test_original_report_archive_is_not_overwritten(self):
        (self.run / 'report.md').write_text('original', encoding='utf-8')
        archive_report(self.run, 'old')
        (self.run / 'report.md').write_text('new', encoding='utf-8')
        archive_report(self.run, 'old')
        self.assertEqual((self.run / 'revision-reports/old/report.md').read_text(encoding='utf-8'), 'original')

    def test_cli_first_migrates_then_resumes_the_repaired_snapshot(self):
        self.check_cli_migration_and_resume([])

    @unittest.skipUnless(os.name == 'nt', 'Windows CPU rate control')
    def test_cpu_limited_repair_carries_successes_and_resumes_same_plan(self):
        self.check_cli_migration_and_resume(['--workers', '1', '--cpu-percent', '5'])

    def check_cli_migration_and_resume(self, extra):
        audit.atomic_json(self.run / 'run.json', {'revision': 'old', 'config': self.config})
        def freeze(root, target, identity, hashes, binaries):
            audit.atomic_json(target / 'stress-source.json', {'identity': identity, 'files': {}})
        command = ['--repair-gaps', '--run', str(self.run), '--no-latest'] + extra
        with mock.patch.object(audit, 'source_identity', return_value=('fixed-source', {})), \
                mock.patch.object(audit, 'freeze_source', side_effect=freeze), \
                mock.patch.object(audit, 'native_binaries', return_value=[]), \
                mock.patch.object(audit, 'bootstrap_catalog', return_value=self.catalog), \
                mock.patch.object(audit, 'execute', return_value=0) as execute, redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main(command), 0)
            created_store, revision = execute.call_args.args[1:3]
            try:
                if extra:
                    self.assertEqual(execute.call_args.args[4]['workers'], 1)
                    self.assertEqual(execute.call_args.args[4]['cpu_percent'], 5)
                rows = created_store.rows(revision)
                self.assertEqual(sum(r['status'] == 'pending' for r in rows), 2)
                self.assertEqual(sum(r['status'] == 'carried' for r in rows), 3)
                self.assertEqual(created_store.rows('old'), self.store.rows('old'))
                # Completing the repair must not make the next identical
                # command create another from-scratch/source revision.
                for row in rows:
                    if row['status'] == 'pending':
                        created_store.complete(row['id'], 'ok', {})
            finally:
                created_store.connection.close()
        with mock.patch.object(audit, 'source_identity', side_effect=AssertionError('must resume pinned repairs')), \
                mock.patch.object(audit, 'execute', return_value=0) as execute, redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main(command + ['--debug-freeze']), 0)
            try:
                self.assertEqual(execute.call_args.args[2], revision)
                self.assertTrue(execute.call_args.args[4]['debug_freeze'])
            finally:
                execute.call_args.args[1].connection.close()


class PressureFixtureRepairTests(unittest.TestCase):
    def test_entry_reserves_background_commanders_automatic_mount(self):
        self.check_vertical_mount('excel_r271', 'commander_royal_horse')

    def test_entry_reserves_proud_knights_steel_horse(self):
        self.check_vertical_mount('excel_r200', 'proud_knight_steel_horse')

    def test_entry_reserves_aaron_zeros_electronic_horse(self):
        self.check_vertical_mount('excel_r318', 'aaron_electronic_horse')

    def check_vertical_mount(self, code, horse_code):
        from wujiang.tactical.engine.core import Battle, Position
        from wujiang.tactical.heroes.registry import create_hero, entry_footprint_offsets
        from wujiang.tools.ai_stress_fixtures import entry_position_allowed
        battle = Battle(width=8, height=8)
        rider = create_hero(code, 2)
        blocker = create_hero('elite_soldier', 1)
        battle.add_unit(blocker, Position(2, 3))
        self.assertEqual(entry_footprint_offsets(rider), [(0, 0), (0, 1)])
        self.assertTrue(battle.can_place_unit(rider, Position(2, 2)))
        self.assertFalse(entry_position_allowed(battle, rider, Position(2, 2)))
        self.assertFalse(entry_position_allowed(battle, rider, Position(3, 7)))
        self.assertTrue(entry_position_allowed(battle, rider, Position(5, 5)))
        battle.add_unit(rider, Position(5, 5))
        horse = battle.units[rider.mounted_on_unit_id]
        self.assertEqual(horse.hero_code, horse_code)
        self.assertEqual(horse.mount_owner_id, rider.unit_id)
        self.assertEqual(battle.unit_cells(horse), [Position(5, 5), Position(5, 6)])

    def test_full_entry_footprint_is_reserved_before_on_enter_summons(self):
        from wujiang.tactical.engine.core import Battle, Position
        from wujiang.tactical.heroes.registry import create_hero
        from wujiang.tools.ai_stress_fixtures import entry_position_allowed
        battle = Battle(width=8, height=8)
        rider = create_hero('dragon_rider', 1)
        blocker = create_hero('elite_soldier', 2)
        battle.add_unit(blocker, Position(3, 2))
        self.assertTrue(battle.can_place_unit(rider, Position(2, 2)))
        self.assertFalse(entry_position_allowed(battle, rider, Position(2, 2)))
        self.assertTrue(entry_position_allowed(battle, rider, Position(5, 5)))
        battle.add_unit(rider, Position(5, 5))
        self.assertTrue(rider.mounted_on_unit_id)

    def test_reaction_declarations_are_validated_and_invalid_candidates_do_not_abort(self):
        from wujiang.tactical.engine.core import ActionError
        from wujiang.tactical.rooms import ai
        from wujiang.tools.ai_stress_fixtures import incoming_reaction_window, FixtureBlocked
        actor = SimpleNamespace(unit_id='focus', player_id=1)
        attacker = SimpleNamespace(player_id=2, action_skills=lambda: [])
        queued = SimpleNamespace(target_unit_ids=['focus'])
        battle = SimpleNamespace(current_turn_bundle_units=lambda: [attacker],
            basic_attack_preview_for_payload=lambda *a: {},
            build_queued_action=mock.Mock(side_effect=[ActionError('cannot attack'), queued]),
            create_reaction_window=lambda q: ('window', q))
        with mock.patch.object(ai, 'attack_payloads_for_action', return_value=[{}, {}]):
            self.assertEqual(incoming_reaction_window(battle, actor), ('window', queued))
        battle.build_queued_action.side_effect = ActionError('cannot act')
        with mock.patch.object(ai, 'attack_payloads_for_action', return_value=[{}]):
            with self.assertRaises(FixtureBlocked):
                incoming_reaction_window(battle, actor)

    def test_blocked_fixture_variants_are_bounded_and_recorded(self):
        from wujiang.tools import ai_stress_worker as worker
        results = [{'status': 'blocked', 'reason': 'no target'}, {'status': 'ok'}]
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(worker, '_run_job_once', side_effect=results) as run:
            result = worker.run_job({'kind': 'skill', 'fixture_variants': 3}, Path(directory), lambda *a, **k: None)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0]['fixture_variant'], 1)
        self.assertEqual(len(result['fixture_attempts']), 2)

    def test_periodic_unsafe_stack_walk_is_not_enabled(self):
        import ast
        source = audit.ROOT / 'src/wujiang/tools/ai_stress_worker.py'
        tree = ast.parse(source.read_text(encoding='utf-8'))
        self.assertFalse(any(isinstance(n, ast.Attribute) and n.attr == 'dump_traceback_later'
                             for n in ast.walk(tree)))


class AreaThreatRepairTests(unittest.TestCase):
    def battle(self, code):
        from wujiang.tactical.engine.core import Battle, Position
        from wujiang.tactical.heroes.registry import create_hero
        battle = Battle(width=6, height=6)
        attacker, target = create_hero(code, 2), create_hero('elite_soldier', 1)
        battle.add_unit(attacker, Position(2, 2))
        battle.add_unit(target, Position(1, 2))
        battle.configure_turn_order([target.unit_id, attacker.unit_id])
        battle.start_battle()
        battle = snapshots.loads(snapshots.dumps(battle))
        return battle, battle.get_unit(attacker.unit_id), battle.get_unit(target.unit_id)

    def test_area_attack_risk_uses_a_complete_legal_declaration_and_restores_state(self):
        from wujiang.tactical.rooms import ai
        battle, attacker, target = self.battle('dragon_rider')
        before = snapshots.dumps(battle)
        with mock.patch.object(ai, 'ai_reachable_positions', return_value=[]):
            score = ai.r19_incoming_position_risk(battle, target)
        self.assertGreaterEqual(score, 0)
        self.assertEqual(snapshots.state_differences(snapshots.loads(before), battle), [])

    def test_two_area_attack_weather_value_accepts_owner_selected_anchors(self):
        from wujiang.tactical.rooms import ai
        battle, attacker, target = self.battle('excel_r060')
        with mock.patch.object(ai, 'ai_reachable_positions', return_value=[]):
            value = ai.r20_weather_combat_value(battle, target, ai.difficulty_profile('standard'))
        self.assertIsInstance(value, float)
        best, pool = ai.r20_pattern_attack_window_value(battle, attacker, [attacker.position])
        self.assertGreater(best, 0)
        self.assertGreater(pool, 0)


if __name__ == '__main__':
    unittest.main()
