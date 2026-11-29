"""Short behavior coverage for the deliberately simplified Eagle Eye heuristic."""
from contextlib import ExitStack
import os
from pathlib import Path
import pickle
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from wujiang.tactical import prediction
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.winged_leopard import EagleEyeSkill, EagleEyeStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai, ai_acceleration


class DummySkill(core.Skill):
    def execute(self, battle, actor, payload):
        raise AssertionError('Counting control must not simulate the target skill')


class RejectControl(core.Trait):
    def accepts_status(self, status):
        return status.name != '鹰眼'


class ExtraUseSkill(DummySkill):
    def additional_battle_uses(self, battle, actor):
        return 1


class IgnoreNonDamage(core.Trait):
    def blocks_skill_non_damage_effects(self):
        return True


class GrantedActive(core.StatusEffect):
    def __init__(self):
        super().__init__('grant', '')
        self.skill = DummySkill('granted', '', '', timing='active')

    def provided_components(self):
        return (self.skill.bind(self.owner),)


class RedirectControl(core.Trait):
    def __init__(self, destination):
        super().__init__('redirect', '')
        self.destination = destination

    def on_targeted(self, battle, ctx):
        if ctx.target is self.owner:
            ctx.target = battle.units[self.destination]


class EagleEyeCountBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(mock.patch.dict(os.environ, {
            'WUJIANG_AI_EXPECTATION_METHOD': 'direct',
            'WUJIANG_AI_DYNAMIC_COMPONENTS': '1',
            'WUJIANG_AI_PROJECTION_QUERIES': '1'}))
        self.stack.enter_context(prediction.prediction_rules(True))
        self.battle = core.Battle(width=10, height=10)
        self.battle.chess_rng = random.Random(825)
        self.actor = self.unit(1, core.Position(2, 2))
        self.skill = EagleEyeSkill()
        self.actor.skills = [self.skill.bind(self.actor)]
        self.enemy = self.unit(2, core.Position(3, 2))
        self.battle.configure_turn_order([self.actor.unit_id, self.enemy.unit_id])
        self.battle.start_battle()
        self.profile = ai.difficulty_profile('standard')
        self.action = next(row for row in self.battle.action_snapshot_for(self.actor)['actions']
                           if row.get('code') == 'eagle_eye')
        self.payload = next(payload for payload in ai.skill_payloads_for_action(
            self.battle, self.actor, self.action)
            if self.enemy in self.skill.get_target_units_for_payload(self.battle, self.actor, payload)
            and self.actor not in self.skill.get_target_units_for_payload(self.battle, self.actor, payload))
        # Stabilize normal serialization bookkeeping before comparing states.
        pickle.dumps(self.battle)

    def unit(self, player, position):
        unit = create_hero('bard', player)
        unit.skills.clear()
        unit.traits.clear()
        self.battle.add_unit(unit, position)
        return unit

    def add_skill(self, unit, code, timing='active', **kwargs):
        skill = DummySkill(code, code, '', timing=timing, **kwargs).bind(unit)
        unit.skills.append(skill)
        return skill

    def state(self):
        return pickle.dumps(self.battle), random.getstate(), ai_acceleration._id_state()

    def score(self):
        before = self.state()
        with ai_acceleration.decision_memo_scope(), ai.ai_enemy_view(self.battle, 1):
            score = ai.score_skill_payload(self.battle, self.actor, self.action,
                                          self.payload, self.profile, instant_only=False)
        self.assertEqual(self.state(), before)
        return score

    def test_counts_active_skills_without_executing_them(self):
        self.assertEqual(self.score(), 24.0)
        self.add_skill(self.enemy, 'active')
        self.assertEqual(self.score(), 60.0)
        self.add_skill(self.enemy, 'passive', timing='passive')
        self.add_skill(self.enemy, 'instant', timing='instant')
        self.assertEqual(self.score(), 60.0)
        self.add_skill(self.enemy, 'another')
        self.assertEqual(self.score(), 96.0)

    def test_exhausted_once_per_battle_skill_is_not_counted(self):
        exhausted = self.add_skill(self.enemy, 'spent', max_uses_per_battle=1)
        exhausted.uses_this_battle = 1
        self.assertEqual(self.score(), 24.0)

    def test_extra_battle_uses_keep_an_active_skill_in_the_count(self):
        skill = ExtraUseSkill('extra', '', '', max_uses_per_battle=1).bind(self.enemy)
        skill.uses_this_battle = 1
        self.enemy.skills.append(skill)
        self.assertEqual(self.score(), 60.0)

    def test_unit_that_cannot_use_skills_only_loses_basic_attack_value(self):
        self.add_skill(self.enemy, 'active')
        self.enemy.cannot_use_skills = True
        self.assertEqual(self.score(), 24.0)

    def test_status_granted_active_skill_is_counted(self):
        self.enemy.add_status(GrantedActive())
        self.assertEqual(self.score(), 60.0)

    def test_no_attack_or_active_skill_has_no_control_value(self):
        self.enemy.cannot_attack = True
        self.assertEqual(self.score(), -1000.0)

    def test_full_duration_repeat_is_rejected_and_short_refresh_is_fractional(self):
        self.add_skill(self.enemy, 'active')
        status = EagleEyeStatus()
        self.enemy.add_status(status)
        self.assertEqual(self.score(), -1000.0)
        status.duration = 2
        self.assertEqual(self.score(), 20.0)
        status.duration = 1
        self.assertEqual(self.score(), 40.0)
        status.duration = None
        self.assertEqual(self.score(), -1000.0)

    def test_friendly_control_is_penalized_and_net_loss_is_rejected(self):
        self.add_skill(self.enemy, 'a')
        self.add_skill(self.enemy, 'b')
        enemy_only = self.score()
        cells = self.skill.chosen_cells(self.battle, self.actor, self.payload)
        ally_cell = next(cell for cell in cells if not self.battle.units_at(cell))
        ally = self.unit(1, ally_cell)
        self.assertAlmostEqual(self.score(), enemy_only - 24 * 1.3)
        self.add_skill(ally, 'a')
        self.add_skill(ally, 'b')
        self.assertEqual(self.score(), -1000.0)

    def test_magic_non_damage_immunity_and_status_rejection(self):
        self.enemy.magic_immunity = True
        self.assertEqual(self.score(), -1000.0)
        self.enemy.magic_immunity = False
        for trait_type in (IgnoreNonDamage, RejectControl):
            with self.subTest(trait=trait_type.__name__):
                self.enemy.traits = [trait_type('immune', '').bind(self.enemy)]
                self.assertEqual(self.score(), -1000.0)

    def test_shield_and_dodge_prevent_control_without_spending_real_defenses(self):
        self.enemy.temporary_shields = 1
        self.assertEqual(self.score(), -1000.0)
        self.assertEqual(self.enemy.temporary_shields, 1)
        self.enemy.temporary_shields = 0
        self.enemy.dodge_charges = 1
        self.assertEqual(self.score(), -1000.0)
        self.assertEqual(self.enemy.dodge_charges, 1)

    def test_redirected_recipient_outside_the_area_is_counted(self):
        recipient = self.unit(2, core.Position(9, 9))
        self.add_skill(recipient, 'a')
        self.add_skill(recipient, 'b')
        self.enemy.traits = [RedirectControl(recipient.unit_id).bind(self.enemy)]
        self.assertEqual(self.score(), 96.0)
        self.assertFalse(recipient.has_status('鹰眼'))

    def test_first_cast_free_then_current_payload_cost_is_penalized(self):
        free = self.score()
        self.skill.sync_turn_scope(self.battle)
        self.skill.uses_this_turn = 1
        cost = self.skill.mana_cost_for_payload(self.battle, self.actor, self.payload)
        self.assertGreater(cost, 0)
        self.assertEqual(self.score(), free - cost * 12)

    def test_chess_duration_bonus_only_values_additional_coverage(self):
        self.actor.chess_duration_bonus = 2
        self.add_skill(self.enemy, 'a')
        self.enemy.add_status(EagleEyeStatus())
        self.assertEqual(self.score(), 60 * 2 / 5)

    def test_actual_status_and_lifetime_are_unchanged(self):
        queued = self.battle.build_queued_action(self.payload)
        self.battle.resolving_action = queued
        self.skill.execute(self.battle, self.actor, queued.payload)
        status = self.enemy.get_status('鹰眼')
        self.assertIsInstance(status, EagleEyeStatus)
        self.assertEqual(status.duration, 3)
        self.assertEqual(status.tick_scope, 'owner_turn_end')
        active = self.add_skill(self.enemy, 'active')
        passive = self.add_skill(self.enemy, 'passive', timing='passive')
        self.assertTrue(status.blocks_skill_use(self.battle, self.enemy, active)[0])
        self.assertFalse(status.blocks_skill_use(self.battle, self.enemy, passive)[0])

    def test_candidate_builder_uses_one_status_replay_per_area_no_nested_scoring(self):
        self.add_skill(self.enemy, 'active')
        before = self.state()
        forbidden = AssertionError('Old expensive control scoring must not run')
        with ExitStack() as stack:
            for name in ('r21_control_score', 'r21_unit_action_opportunities',
                         'reviewed_r18_effect_score', 'skill_payload_has_effective_enemy_impact'):
                stack.enter_context(mock.patch.object(ai, name, side_effect=forbidden))
            execute = stack.enter_context(mock.patch.object(EagleEyeSkill, 'execute',
                autospec=True, side_effect=EagleEyeSkill.execute))
            with ai_acceleration.decision_memo_scope(), ai.ai_enemy_view(self.battle, 1):
                payloads = ai.skill_payloads_for_action(self.battle, self.actor, self.action)
                rows = ai.build_skill_candidates(self.battle, self.actor, self.action,
                                                  self.profile, instant_only=False)
                self.assertEqual(execute.call_count, len(payloads))
        self.assertTrue(rows)
        self.assertTrue(all(row.score > 0 for row in rows))
        self.assertEqual(self.state(), before)

    def test_owned_impact_uses_the_same_net_control_rule(self):
        before = self.state()
        with ai.ai_enemy_view(self.battle, 1):
            self.assertTrue(self.skill.ai_effective_enemy_impact(
                self.battle, self.actor, self.payload, [], None, self.action))
        self.assertEqual(self.state(), before)
        self.enemy.magic_immunity = True
        with ai.ai_enemy_view(self.battle, 1):
            self.assertFalse(self.skill.ai_effective_enemy_impact(self.battle, self.actor, self.payload))


if __name__ == '__main__':
    unittest.main()
