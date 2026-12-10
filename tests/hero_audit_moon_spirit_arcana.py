"""R168 奥义的正式逐段结算、失败清点和标准 AI 实战。"""

import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.moon_spirit import MoonSpiritAttackTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class ArcanaDamageTrace(core.BattleFieldEffect):
    def __init__(self):
        super().__init__('奥义审计分段')
        self.segments = []

    def record(self, battle, ctx):
        action = battle.resolving_action
        if action is not None and action.payload.get('effect_code') == 'moon_arcana_segment':
            self.segments.append((action.payload.get('segment_index'), ctx.actual_damage,
                                  ctx.shield_consumed, ctx.target.current_hp))

    def on_damage_cancelled(self, battle, ctx):
        self.record(battle, ctx)

    def on_after_damage(self, battle, ctx):
        self.record(battle, ctx)


class MoonArcanaAudit(GreatGodChoices):
    @staticmethod
    def points(actor):
        return next(trait for trait in actor.traits if isinstance(trait, MoonSpiritAttackTrait))

    @staticmethod
    def cast(actor, target):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='moon_arcana', target_unit_id=target.unit_id)

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    def arcana_board(self, target_code):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.chess_rng = random.Random(seed)
        actor = create_hero('excel_r168', 1)
        target = create_hero(target_code, 2)
        witness = create_hero('elite_soldier', 2)
        battle.add_unit(actor, core.Position(4, 4))
        battle.add_unit(target, core.Position(9, 4))
        battle.add_unit(witness, core.Position(10, 4))
        for unit in (target, witness):
            unit.max_health = unit.current_hp = 8
            unit.shields = 0
        target.base_stats.defense = 3
        battle.configure_turn_order([unit.unit_id for unit in (actor, target, witness)])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), actor)
        return battle, actor, target, witness

    def shields_damage_early_destruction_and_owner_cooldown(self):
        battle, actor, target, witness = self.arcana_board('elite_soldier')
        actor.current_mana = 4
        trait, skill = self.points(actor), actor.get_skill('moon_arcana')
        action = self.cast(actor, target)
        with self.assertRaisesRegex(core.ActionError, '没有奥义计数点'):
            battle.perform_action(action)
        self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining, actor.current_mana, target.current_hp),
                         (0, 0, 4, 8))

        # Seed an accumulated charge so this case isolates what a real cast spends.
        trait.arcana_points = 4
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.cast(actor, witness))
        self.assertEqual((trait.arcana_points, actor.current_mana, skill.uses_this_battle), (4, 4, 0))
        target.shields = 2
        trace = ArcanaDamageTrace()
        battle.add_field_effect(trace)
        self.play(battle, action)
        first = list(trace.segments)
        self.assertEqual(first, [(1, 0, True, 8), (2, 0, True, 8), (3, 0.5, False, 7.5), (4, 0.5, False, 7)])
        self.assertEqual((target.total_shields(), target.current_hp, trait.arcana_points,
                          actor.current_mana, skill.uses_this_battle, skill.cooldown_remaining), (0, 7, 0, 4, 1, 3))

        trait.arcana_points = 3
        cooldowns = []
        for remaining in (2, 1, 0):
            for next_unit in (target, witness, actor):
                self.play(battle, {'type': 'end_turn'})
                self.assertIs(battle.current_turn_unit(), next_unit)
                self.assertEqual(skill.cooldown_remaining, remaining)
            cooldowns.append(remaining)
            if remaining:
                with self.assertRaisesRegex(core.ActionError, '冷却'):
                    battle.perform_action(action)
                self.assertEqual((trait.arcana_points, target.current_hp), (3, 7))

        target.current_hp = 0.5
        trace.segments.clear()
        self.play(battle, action)
        atomic_json(Path('outcome.json'), dict(first_segments=first, cooldown_by_owner_round=cooldowns,
                    lethal_segments=trace.segments, points_after=trait.arcana_points, mana_after=actor.current_mana,
                    remaining_enemy=witness.unit_id in battle.units))
        self.assertNotIn(target.unit_id, battle.units)
        self.assertIn(witness.unit_id, battle.units)
        self.assertEqual(trace.segments, [(1, 0.5, False, 0)])
        self.assertFalse(battle.pending_followup_actions)
        self.assertEqual((trait.arcana_points, actor.current_mana, skill.uses_this_battle, skill.cooldown_remaining),
                         (0, 4, 2, 3))

    def evading_the_declared_cell_breaks_arcana_but_still_spends_charge(self):
        def evade(segment):
            battle, actor, target, witness = self.arcana_board('excel_r162')
            actor.current_mana, target.current_mana = 4, 1
            trait, skill = self.points(actor), actor.get_skill('moon_arcana')
            trait.arcana_points = 3
            trace = ArcanaDamageTrace()
            battle.add_field_effect(trace)
            action = self.cast(actor, target)
            battle.perform_action(action)
            self.assertIsNotNone(battle.pending_chain)
            first = battle.pending_chain.queued_action
            self.assertEqual((first.action_type, first.payload.get('effect_code'), first.payload.get('segment_index')),
                             ('skill_effect', 'moon_arcana_segment', 1))
            self.assertEqual((trait.arcana_points, target.current_hp), (0, 8))
            if segment == 2:
                battle.perform_action({'type': 'chain_skip'})
            self.assertIsNotNone(battle.pending_chain)
            queued = battle.pending_chain.queued_action
            self.assertEqual((queued.action_type, queued.payload.get('effect_code'), queued.payload.get('segment_index')),
                             ('skill_effect', 'moon_arcana_segment', segment))
            self.assertEqual(battle.pending_chain.current_unit_id(), target.unit_id)
            self.assertIn('evasion', {option.action_code for option in battle.pending_chain.options_by_unit[target.unit_id]})
            reaction = dict(type='chain_react', unit_id=target.unit_id, action_code='evasion', x=9, y=5)
            self.play(battle, reaction)
            self.assertEqual((target.position, target.current_mana), (core.Position(9, 5), 0.5))
            self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining, actor.current_mana, witness.current_hp),
                             (1, 3, 4, 8))
            self.assertFalse(battle.pending_followup_actions)
            return dict(action=action, reaction=reaction, points=trait.arcana_points, hp=target.current_hp,
                        actual_segments=[index for index, *_ in trace.segments])

        at_first_hit = evade(1)
        at_second_hit = evade(2)
        atomic_json(Path('outcome.json'), dict(at_first_hit=at_first_hit, at_second_hit=at_second_hit))
        self.assertEqual((at_first_hit['hp'], at_first_hit['points'], at_first_hit['actual_segments']), (8, 0, []))
        self.assertEqual((at_second_hit['hp'], at_second_hit['points'], at_second_hit['actual_segments']), (7.5, 0, [1]))

    def standard_uses_the_charged_arcana_to_finish_a_target(self):
        actor = create_hero('excel_r168', 1)
        vulnerable, protected = (create_hero('elite_soldier', 2) for _ in range(2))
        battle = self.make_board([(actor, 4, 4), (vulnerable, 9, 4), (protected, 4, 9)],
                                 (actor, vulnerable, protected))
        actor.current_mana = 0
        self.points(actor).arcana_points = 4
        vulnerable.max_health, vulnerable.current_hp = 8, 2
        protected.max_health = protected.current_hp = 8
        vulnerable.base_stats.defense = protected.base_stats.defense = 2
        vulnerable.shields, protected.shields = 0, 4
        for unit in (vulnerable, protected):
            self.assertNotIn(unit.unit_id, battle.basic_attack_target_ids_for_payload(actor))
            self.assertTrue(battle.unit_target_in_range_and_line(actor, unit, 5))
        control = self.cast(actor, vulnerable)
        shield_control = self.cast(actor, protected)
        self.save_board(battle, actor, '四点无魔，范5斩杀两血受体；另一位同样合法但有四层护盾',
                        roster=[dict(unit_id=unit.unit_id, code=unit.hero_code) for unit in battle.all_units()])
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        shielded = CatChoiceAudit.restore(raw)
        self.play(shielded, shield_control)
        shield_user = shielded.get_unit(protected.unit_id)
        self.assertEqual((shield_user.current_hp, shield_user.total_shields()), (8, 0))
        self.assertEqual(shielded.get_unit(vulnerable.unit_id).current_hp, 2)

        def finish(board, action):
            source = board.get_unit(actor.unit_id)
            self.play(board, action)
            self.assertNotIn(vulnerable.unit_id, board.units)
            shield_user = board.get_unit(protected.unit_id)
            self.assertEqual((shield_user.current_hp, shield_user.total_shields()), (8, 4))
            self.assertEqual((self.points(source).arcana_points, source.current_mana,
                              source.get_skill('moon_arcana').cooldown_remaining), (0, 0, 3))
            return dict(destroyed=vulnerable.unit_id, protected_shields=shield_user.total_shields(),
                        points=self.points(source).arcana_points, mana=source.current_mana)

        record = dict(shield_control=shield_control, shield_control_remaining_hp=shield_user.current_hp,
                      manual=control, manual_result=finish(CatChoiceAudit.restore(raw), control))
        standard = CatChoiceAudit.restore(raw)
        chosen, chosen_actor = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        record['standard_choice'] = chosen
        atomic_json(Path('outcome.json'), record)
        self.assertEqual((chosen.get('skill_code'), chosen.get('target_unit_id'), getattr(chosen_actor, 'unit_id', None)),
                         ('moon_arcana', vulnerable.unit_id, actor.unit_id))
        record['standard_result'] = finish(standard, chosen)
        self.assertEqual(record['standard_result'], record['manual_result'])
        atomic_json(Path('outcome.json'), record)
