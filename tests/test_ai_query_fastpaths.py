"""Boundaries for native qualification, stored discovery and per-edge guards."""
from pathlib import Path
from contextlib import contextmanager
import os
import pickle
import random
import sys
import unittest
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parent)]
import test_ai_stat_queries as fixtures
from wujiang.tactical import direct_queries, prediction
from wujiang.tactical.component_providers import readonly_component_fields
from wujiang.tactical.engine import core
from wujiang.tactical.query_purity import ReadonlyQueries, UnsupportedQuery, position_queries_readonly
from wujiang.tactical.rooms import ai


class Child(core.Skill):
    def __init__(self):
        super().__init__('query_child', 'child', '')

    def execute(self, battle, actor, payload):
        pass


class FixedStatus(core.StatusEffect):
    def __init__(self, first=None, second=None):
        super().__init__('fixed', '')
        self.first, self.second = first, second

    @readonly_component_fields('first', 'second', optional=True)
    def provided_components(self):
        return tuple(child for child in (self.first, self.second) if child is not None)


class RequiredStatus(FixedStatus):
    @readonly_component_fields('first', 'second')
    def provided_components(self):
        return self.first, self.second


class StepField(core.BattleFieldEffect):
    def __init__(self):
        super().__init__('step field')

    def normal_movement_step_cost(self, battle, unit, start, end, cost):
        return cost + 2


@contextmanager
def replace_code(function, code):
    original = function.__code__
    try:
        function.__code__ = code
        yield
    finally:
        function.__code__ = original


class QueryFastpathTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.DirectStatQueryTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.battle, self.actor = self.fixture.battle, self.fixture.actor
        self.child = Child().bind(self.actor)
        self.status = FixedStatus(self.child).bind(self.actor)
        self.actor.statuses.append(self.status)
        self.fixture.stack.enter_context(mock.patch.dict(os.environ, {
            'WUJIANG_AI_FIXED_COMPONENT_DISCOVERY': '1', 'WUJIANG_AI_DEFAULT_STEP_COST': '1',
            'WUJIANG_AI_NATIVE_QUERY_FIELDS': '1'}))
        from wujiang.platform.ai_prediction_native import load_kernel
        self.kernel = load_kernel()
        if not hasattr(self.kernel, 'readonly_component_state'):
            self.skipTest('Native query fields not built')

    def cost(self):
        return self.battle.normal_movement_step_cost(self.actor, core.Position(2, 2), core.Position(2, 3))

    def compare_components(self):
        result = direct_queries.component_snapshot(self.battle, self.actor)
        self.assertIsNotNone(result)
        self.assertEqual([id(c) for c in result], [id(c) for c in self.actor.iter_components()])
        return result

    def test_fixed_children_order_skill_dedup_and_triggered_definitions(self):
        other = Child().bind(self.actor)
        self.actor.skills.append(self.child)
        self.status.second = other
        self.actor._triggered_skill_definitions = {'child': self.child, 'other': other}
        with ai.ai_enemy_view(self.battle, 1):
            self.compare_components()

    def test_non_skill_child_duplicates_are_preserved(self):
        part = core.StatusEffect('child status', '').bind(self.actor)
        self.status.first = self.status.second = part
        with ai.ai_enemy_view(self.battle, 1):
            self.assertEqual(self.compare_components().count(part), 2)

    def test_optional_missing_child_and_required_none(self):
        with ai.ai_enemy_view(self.battle, 1):
            self.status.first = None
            self.compare_components()
            self.actor.statuses[:] = [RequiredStatus(None, None).bind(self.actor)]
            self.assertIsNone(direct_queries.component_snapshot(self.battle, self.actor))

    def test_nested_provider_conservatively_falls_back(self):
        self.status.first = FixedStatus(Child().bind(self.actor)).bind(self.actor)
        with ai.ai_enemy_view(self.battle, 1):
            self.assertIsNone(direct_queries.component_snapshot(self.battle, self.actor))

    def test_changed_provider_is_not_executed_by_qualification(self):
        def changed(self):
            raise AssertionError('unknown provider invoked')
        with ai.ai_enemy_view(self.battle, 1), replace_code(FixedStatus.provided_components, changed.__code__):
            self.assertIsNone(direct_queries.component_snapshot(self.battle, self.actor))

    def test_suppression_and_plain_summon_keep_original_components(self):
        self.actor.traits.append(core.Trait('plain', '').bind(self.actor))
        self.status.suppresses_innate_traits = True
        with ai.ai_enemy_view(self.battle, 1):
            self.compare_components()
            self.actor.is_summon = True
            self.compare_components()

    def test_banish_and_custom_bench_method_fall_back(self):
        with ai.ai_enemy_view(self.battle, 1):
            self.actor.banished = True
            self.assertIsNone(direct_queries.component_snapshot(self.battle, self.actor))
            self.actor.banished = False
            self.actor.is_bp_benched = lambda: True
            self.assertIsNone(direct_queries.component_snapshot(self.battle, self.actor))

    def test_noop_pass_rechecks_the_actual_child_hook(self):
        with ai.ai_enemy_view(self.battle, 1):
            self.assertTrue(direct_queries.empty_hook_pass(self.battle, 'sync_linked_state'))
            self.child.sync_linked_state = lambda battle: None
            self.assertFalse(direct_queries.empty_hook_pass(self.battle, 'sync_linked_state'))

    def test_native_fields_match_python_on_nested_shared_and_cyclic_data(self):
        values = [None, 0, 3.5, True, 'text', b'bytes', core.Position(1, 1),
                  {'a': [1, 2], 'b': {3, 4}}, frozenset({1, 2})]
        cycle = []
        cycle.append(cycle)
        values.append(cycle)
        checker = ReadonlyQueries(self.kernel, core)
        for value in values:
            with self.subTest(kind=type(value).__name__):
                self.status.extra = value
                plan = checker.plan(type(self.status))
                self.assertEqual(checker.component(self.status, self.actor),
                                 checker._component_original(self.status, self.actor, plan))

    def test_native_fields_reject_unknown_values_and_instance_hooks(self):
        checker = ReadonlyQueries(self.kernel, core)
        self.status.extra = object()
        with self.assertRaises(UnsupportedQuery):
            checker.component(self.status, self.actor)
        del self.status.extra
        self.status.modify_stat = lambda name, value: value
        with self.assertRaises(UnsupportedQuery):
            checker.component(self.status, self.actor)

    def test_cost_cache_hits_without_state_rng_or_id_changes(self):
        from wujiang.tactical.rooms.ai_acceleration import _id_state
        before = pickle.dumps(self.battle), random.getstate(), _id_state()
        with ai.ai_enemy_view(self.battle, 1):
            self.assertEqual(self.cost(), 1)
            self.assertEqual(self.cost(), 1)
            self.assertGreater(prediction._session.get()['statistics'].get('default_movement_cost_hits', 0), 0)
        self.assertEqual(before, (pickle.dumps(self.battle), random.getstate(), _id_state()))

    def test_changed_child_instance_step_hook_invalidates_cache(self):
        with ai.ai_enemy_view(self.battle, 1):
            self.assertEqual(self.cost(), 1)
            self.child.normal_movement_step_cost = lambda battle, unit, start, end, cost: cost + 3
            self.assertEqual(self.cost(), 4)

    def test_added_field_and_changed_component_list_invalidate_cache(self):
        with ai.ai_enemy_view(self.battle, 1):
            self.assertEqual(self.cost(), 1)
            self.battle.field_effects.append(StepField())
            self.assertEqual(self.cost(), 3)
            self.battle.field_effects.clear()
            replacement = Child().bind(self.actor)
            replacement.normal_movement_step_cost = lambda battle, unit, start, end, cost: cost + 4
            self.status.first = replacement
            self.assertEqual(self.cost(), 5)

    def test_changed_default_hook_code_invalidates_cache(self):
        def changed(self, battle, unit, start, end, current_cost):
            return current_cost + 1
        with ai.ai_enemy_view(self.battle, 1):
            self.assertEqual(self.cost(), 1)
            with replace_code(core.BattleComponent.normal_movement_step_cost, changed.__code__):
                self.assertFalse(direct_queries.default_movement_cost(self.battle, self.actor))
                self.assertGreater(self.cost(), 1)

    def test_steps_revalidate_between_mutating_terrain_queries(self):
        old = self.battle.terrain_step_allowed
        calls = []
        def changing(unit, start, end, **kwargs):
            calls.append(1)
            if len(calls) == 3:
                self.child.normal_movement_step_cost = lambda battle, unit, start, end, cost: cost + 3
            return old(unit, start, end, **kwargs)
        def collect(flag):
            calls.clear()
            vars(self.child).pop('normal_movement_step_cost', None)
            with mock.patch.dict(os.environ, {'WUJIANG_AI_DEFAULT_STEP_COST': flag}):
                return self.battle.reachable_positions(self.actor, max_distance=3, use_movement_cost=True)
        with ai.ai_enemy_view(self.battle, 1), mock.patch.object(self.battle, 'terrain_step_allowed', changing):
            self.assertEqual(collect('1'), collect('0'))

    def test_legacy_and_summon_do_not_build_local_step_proof(self):
        self.assertFalse(direct_queries.default_movement_cost(self.battle, self.actor))
        with ai.ai_enemy_view(self.battle, 1):
            self.actor.is_summon = True
            self.assertFalse(direct_queries.default_movement_cost(self.battle, self.actor))
            self.assertFalse(prediction._session.get().get('default_step_proofs'))

    def test_chain_trait_suppression_is_current_for_every_snapshot(self):
        trait = core.Trait('suppressed during chain', '').bind(self.actor)
        self.actor.traits.append(trait)
        action = core.QueuedAction('attack', self.actor.unit_id, 'test', 1,
            {'suppress_target_traits_during_chain': True}, target_unit_ids=[self.actor.unit_id])
        with ai.ai_enemy_view(self.battle, 1):
            for phase in ('_opening_reaction_action', '_reaction_trait_suppression_action', 'pending_chain'):
                with self.subTest(phase=phase):
                    value = core.ReactionWindow(1, action, [], {}) if phase == 'pending_chain' else action
                    with mock.patch.object(self.battle, phase, value, create=True):
                        self.assertNotIn(trait, self.compare_components())
                        action.payload['suppress_target_traits_during_chain'] = False
                        self.assertIn(trait, self.compare_components())
                        action.payload['suppress_target_traits_during_chain'] = True

    def test_unknown_chain_objects_decline_without_truth_hooks(self):
        class Unknown:
            def __bool__(self):
                raise AssertionError('unknown truth hook executed')
        with ai.ai_enemy_view(self.battle, 1), mock.patch.object(self.battle, '_opening_reaction_action', Unknown(), create=True):
            self.assertIsNone(direct_queries.component_snapshot(self.battle, self.actor))
            self.assertFalse(position_queries_readonly(self.battle.all_units()))

    def test_active_chain_declines_an_existing_step_cache(self):
        with ai.ai_enemy_view(self.battle, 1):
            self.assertEqual(self.cost(), 1)
            self.assertTrue(prediction._session.get().get('default_step_proofs'))
            self.battle.pending_chain = object()
            self.assertFalse(direct_queries.default_movement_cost(self.battle, self.actor))
