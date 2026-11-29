"""Copied skills keep their own prerequisites, never acquire source traits."""
from pathlib import Path
import random
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src')]
from wujiang.tactical import prediction
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.mercury_hero_r281 import MercuryFormTrait
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_acceleration import _id_state
from wujiang.platform.id_sequence import isolated_ids
from wujiang.tools import ai_stress_state as snapshots


class CopiedDependencyTests(unittest.TestCase):
    def setUp(self):
        self.battle = core.Battle(width=12, height=12)
        self.actor = create_hero('excel_r022', 1)
        self.source = create_hero('excel_r281', 2)
        self.battle.add_unit(self.actor, core.Position(4, 4))
        self.battle.add_unit(self.source, core.Position(6, 4))
        self.battle.configure_turn_order([self.actor.unit_id, self.source.unit_id])
        self.battle.start_battle()
        self.actor.mana_points = 3
        # Match the worker's loaded-input boundary, including Unit migrations.
        actor_id, source_id = self.actor.unit_id, self.source.unit_id
        self.battle = snapshots.loads(snapshots.dumps(self.battle))
        self.actor = self.battle.get_unit(actor_id)
        self.source = self.battle.get_unit(source_id)
        self.mimic = self.actor.get_skill('mimic_skill')

    def test_missing_dependency_is_unavailable_without_borrowing_source_trait(self):
        for code in ('mercury_human_form', 'mercury_frog_form', 'mercury_metal_form'):
            with self.subTest(code=code):
                copied = self.mimic.borrowed_skill(self.actor, self.source, code)
                copied.sync_turn_scope(self.battle)
                before = snapshots.dumps(self.battle), random.getstate(), _id_state()
                with self.mimic.copying(self.actor, copied, reserve_point=True):
                    available, reason = copied.can_use(self.battle, self.actor, {})
                self.assertFalse(available)
                self.assertIn('水银形态', reason)
                self.assertIn('特性', reason)
                self.assertFalse(any(isinstance(t, MercuryFormTrait) for t in self.actor.traits))
                self.assertEqual(snapshots.state_differences(snapshots.loads(before[0]), self.battle), [])
                self.assertEqual(before[1:], (random.getstate(), _id_state()))

    def test_preview_reports_all_three_missing_dependencies(self):
        preview = self.mimic.preview(self.battle, self.actor)
        source = next(row for row in preview['selection']['targets'] if row['unit_id'] == self.source.unit_id)
        actions = {row['code']: row['action'] for row in source['skills']}
        for code in ('mercury_human_form', 'mercury_frog_form', 'mercury_metal_form'):
            self.assertIn(code, actions)
            self.assertFalse(actions[code]['available'])
            self.assertIn('特性', actions[code]['reason'])

    def test_illegal_declaration_has_explicit_reason_and_does_not_pay(self):
        for code in ('mercury_human_form', 'mercury_frog_form', 'mercury_metal_form'):
            self.mimic.borrowed_skill(self.actor, self.source, code).sync_turn_scope(self.battle)
        before = snapshots.dumps(self.battle), random.getstate(), _id_state()
        payload = dict(type='skill', unit_id=self.actor.unit_id, skill_code='mimic_skill',
                       target_unit_id=self.source.unit_id, mimic_skill_code='mercury_human_form', copied_payload={})
        available, reason = self.mimic.can_use(self.battle, self.actor, payload)
        self.assertFalse(available)
        self.assertIn('特性', reason)
        with isolated_ids(), self.assertRaisesRegex(core.ActionError, '特性'):
            self.battle.build_queued_action(payload)
        self.assertEqual(snapshots.state_differences(snapshots.loads(before[0]), self.battle), [])
        self.assertEqual(before[1:], (random.getstate(), _id_state()))

    def test_full_ai_continues_and_restores_input(self):
        before = snapshots.dumps(self.battle), random.getstate(), _id_state()
        with prediction.prediction_rules(True):
            choice, actor = ai.choose_turn_bundle_action(self.battle, [self.actor], 'standard')
        self.assertIsNotNone(choice)
        self.assertIs(actor, self.actor)
        self.assertNotIn(choice.get('mimic_skill_code'),
                         {'mercury_human_form', 'mercury_frog_form', 'mercury_metal_form'})
        self.assertEqual(snapshots.state_differences(snapshots.loads(before[0]), self.battle), [])
        self.assertEqual(before[1:], (random.getstate(), _id_state()))

    def test_direct_execution_without_dependency_raises_action_error(self):
        copied = self.mimic.borrowed_skill(self.actor, self.source, 'mercury_metal_form')
        with self.assertRaisesRegex(core.ActionError, '特性'):
            copied.execute(self.battle, self.actor, {})


if __name__ == '__main__':
    unittest.main()
