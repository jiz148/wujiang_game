"""Exact rollback and conservative admission for stored runtime children."""
from contextlib import ExitStack
from pathlib import Path
import random
import sys
import unittest
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src')]
from wujiang.tactical import prediction
from wujiang.tactical.component_providers import readonly_runtime_children
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.mechanics.mimic import MimicSkill
from wujiang.tactical.owned_checkpoint import StoredRuntimeProof, UnsupportedChildren
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_acceleration import _id_state
from wujiang.platform.ai_prediction_native import load_kernel
from wujiang.tools import ai_stress_state as snapshots


class MappingSubclass(dict):
    calls = 0
    def values(self):
        type(self).calls += 1
        raise AssertionError('qualification must not execute a custom iterator')


class SequenceChildren(core.StatusEffect):
    @readonly_runtime_children('children')
    def runtime_children(self):
        return self.children


class SingleChild(core.StatusEffect):
    @readonly_runtime_children('child', shape='single')
    def runtime_children(self):
        return (self.child,)


class PropertyChildren(core.StatusEffect):
    calls = 0
    @property
    def children(self):
        type(self).calls += 1
        raise AssertionError('qualification must not evaluate a property')

    @readonly_runtime_children('children')
    def runtime_children(self):
        return self.children


class RuntimeCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(prediction.prediction_rules(True))
        self.stack.enter_context(mock.patch.dict('os.environ', {
            'WUJIANG_AI_EXPECTATION_METHOD': 'direct', 'WUJIANG_AI_STORED_CHILD_CHECKPOINTS': '1'}))
        self.kernel = load_kernel()
        if self.kernel is None:
            self.skipTest('Optional native checkpoint module is unavailable')
        battle = core.Battle(width=10, height=10)
        battle.chess_rng = random.Random(35)
        actor, source = create_hero('excel_r022', 1), create_hero('bard', 2)
        battle.add_unit(actor, core.Position(3, 3))
        battle.add_unit(source, core.Position(5, 3))
        mimic = actor.get_skill('mimic_skill')
        for definition in source.skills:
            if mimic.copyable(definition):
                mimic.borrowed_skill(actor, source, definition.code)
        self.battle = snapshots.loads(snapshots.dumps(battle))
        self.actor = self.battle.get_unit(actor.unit_id)
        self.mimic = self.actor.get_skill('mimic_skill')
        self.child = next(iter(self.mimic.borrowed.values()))

    def evidence(self):
        return StoredRuntimeProof(self.kernel, core).check(self.battle)

    def warm(self):
        for _ in range(21):
            with ai.ai_probe_rollback(self.battle):
                pass

    def test_real_copied_children_reuse_and_restore_nested_exception(self):
        before = snapshots.dumps(self.battle), random.getstate(), _id_state()
        events = []
        with prediction.prediction_observer(events.append), ai.ai_enemy_view(self.battle, 1):
            self.warm()
            for _ in range(3):
                with ai.ai_probe_rollback(self.battle):
                    self.child.uses_this_turn = 7
                    self.actor.current_hp = 0.5
                    with self.assertRaisesRegex(ValueError, 'nested'):
                        with ai.ai_probe_rollback(self.battle):
                            self.child.uses_this_turn = 12
                            raise ValueError('nested')
                    self.assertEqual(self.child.uses_this_turn, 7)
                self.assertEqual(self.child.uses_this_turn, 0)
        self.assertEqual(snapshots.state_differences(snapshots.loads(before[0]), self.battle), [])
        self.assertEqual(before[1:], (random.getstate(), _id_state()))
        self.assertGreater(events[-1]['statistics'].get('direct_checkpoint_reuses', 0), 0)

    def test_short_queries_keep_original_path_without_speculative_capture(self):
        with ai.ai_enemy_view(self.battle, 1), mock.patch(
                'wujiang.tactical.direct_checkpoint.DirectSnapshot',
                side_effect=AssertionError('a short query must not build a speculative graph')):
            for _ in range(16):
                with ai.ai_probe_rollback(self.battle):
                    self.child.uses_this_turn = 5
                self.assertEqual(self.child.uses_this_turn, 0)
            stats = prediction._session.get()['statistics']
            self.assertEqual(stats.get('direct_checkpoint_captures', 0), 0)
            self.assertEqual(stats.get('stored_runtime_children_admission_misses', 0), 16)

    def test_mapping_topology_aliases_and_new_children_invalidate_capture(self):
        with ai.ai_enemy_view(self.battle, 1):
            self.warm()
            self.mimic.borrowed['alias'] = self.child
            new = self.actor.get_skill('fly_leap') if 'fly_leap' in self.actor.skill_map() else self.actor.skills[0]
            self.mimic.borrowed['new'] = new
            before = snapshots.dumps(self.battle)
            with ai.ai_probe_rollback(self.battle):
                del self.mimic.borrowed['alias']
                new.uses_this_turn += 3
                self.mimic.borrowed.clear()
            self.assertEqual(snapshots.state_differences(snapshots.loads(before), self.battle), [])
            self.assertIs(self.mimic.borrowed['alias'], self.child)
            self.assertGreaterEqual(prediction._session.get()['statistics'].get('direct_checkpoint_captures', 0), 2)

    def test_custom_mapping_is_rejected_without_calling_values(self):
        self.mimic.borrowed = MappingSubclass(self.mimic.borrowed)
        MappingSubclass.calls = 0
        with self.assertRaises(UnsupportedChildren):
            self.evidence()
        self.assertEqual(MappingSubclass.calls, 0)

    def test_missing_storage_and_foreign_children_decline(self):
        for children in (None, [], {'bad': object()}):
            with self.subTest(kind=type(children)):
                self.mimic.borrowed = children
                with self.assertRaises(UnsupportedChildren):
                    self.evidence()

    def test_instance_override_declines_without_calling_it(self):
        called = []
        self.mimic.runtime_children = lambda: called.append(1)
        with self.assertRaises(UnsupportedChildren):
            self.evidence()
        self.assertEqual(called, [])

    def test_property_storage_declines_without_getter(self):
        part = PropertyChildren('property', '').bind(self.actor)
        self.actor.statuses.append(part)
        PropertyChildren.calls = 0
        with self.assertRaises(UnsupportedChildren):
            self.evidence()
        self.assertEqual(PropertyChildren.calls, 0)

    def test_sequence_and_single_child_declarations_use_current_storage(self):
        sequence = SequenceChildren('sequence', '').bind(self.actor)
        sequence.children = [self.child]
        single = SingleChild('single', '').bind(self.actor)
        single.child = self.child
        self.actor.statuses.extend([sequence, single])
        self.assertIsNotNone(self.evidence())
        sequence.children = (self.child,)
        self.assertIsNotNone(self.evidence())
        single.child = None
        with self.assertRaises(UnsupportedChildren):
            self.evidence()

    def test_changed_declaration_rejects_previously_saved_checkpoint(self):
        function = MimicSkill.runtime_children
        declaration = function._readonly_runtime_children
        try:
            with ai.ai_enemy_view(self.battle, 1):
                self.warm()
                count = prediction._session.get()['statistics'].get('direct_checkpoint_fallbacks', 0)
                del function._readonly_runtime_children
                with ai.ai_probe_rollback(self.battle):
                    self.child.uses_this_turn = 9
                self.assertGreater(prediction._session.get()['statistics'].get('direct_checkpoint_fallbacks', 0), count)
                self.assertEqual(self.child.uses_this_turn, 0)
        finally:
            function._readonly_runtime_children = declaration

    def test_changed_provider_code_is_not_accepted_by_declaration(self):
        function = MimicSkill.runtime_children
        previous = function.__code__
        try:
            function.__code__ = (lambda self: ()).__code__
            with self.assertRaises(UnsupportedChildren):
                self.evidence()
        finally:
            function.__code__ = previous

    def test_declaration_validates_shape(self):
        for field, shape in (('not a field', 'values'), ('borrowed', 'unknown')):
            with self.assertRaises(TypeError):
                readonly_runtime_children(field, shape=shape)


if __name__ == '__main__':
    unittest.main()
