"""R167 actual handoffs distinguish field, pulse and recipient clocks."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.arrow_king import ArrowRainField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ArrowRainClockAudit(GreatGodChoices):
    @staticmethod
    def rain(actor):
        return dict(type='skill', unit_id=actor.unit_id, skill_code='arrow_rain',
                    cells=[dict(x=x, y=y) for x in (8, 9, 10) for y in (5, 6, 7)])

    def play(self, battle, action):
        battle.perform_action(action)
        self.settle(battle)

    @staticmethod
    def end_action(unit):
        return dict(type='end_turn', unit_id=unit.unit_id)

    def end(self, battle, unit):
        self.assertIs(battle.current_turn_unit(), unit)
        self.play(battle, self.end_action(unit))

    def rain_field_uses_caster_cycles_but_ticks_each_enemy_slot(self):
        actor = create_hero('excel_r167', 1)
        ally = create_hero('bard', 1)
        foes = tuple(create_hero('bard', 2) for _ in range(4))
        witness = create_hero('elite_soldier', 2)
        witness.max_health = witness.current_hp = 24
        witness.base_stats.defense = 4
        order = (actor, foes[0], ally, *foes[1:])
        pieces = [(actor, 5, 5), (ally, 2, 6), (witness, 9, 6),
                  *((foe, x, 3) for foe, x in zip(foes, (11, 12, 13, 14), strict=True))]
        battle = self.make_board(pieces, order)
        self.assertEqual(len(battle.all_units()), 30)
        cast = self.rain(actor)
        damage = battle.damage_rule.calculate_damage(actor.stat('attack'), witness.stat('defense'))
        self.assertGreater(damage, 0)
        self.play(battle, cast)
        skill = actor.get_skill('arrow_rain')
        fields = [field for field in battle.field_effects if isinstance(field, ArrowRainField)]
        self.assertEqual(len(fields), 1)
        field = fields[0]
        self.assertEqual((skill.cooldown_remaining, witness.current_hp), (3, 24 - damage))
        rows = []
        record = dict(cast=cast, damage=damage, immediate_hp=witness.current_hp,
                      observed_handoffs=rows)

        def cycle(number):
            handoffs = []
            for unit in order:
                before = witness.current_hp
                active = field in battle.field_effects
                self.end(battle, unit)
                row = dict(caster_cycle=number, ended=unit.unit_id, side=unit.player_id,
                           hp_before=before, hp_after=witness.current_hp,
                           field_before=active, field_after=field in battle.field_effects,
                           cooldown=skill.cooldown_remaining)
                handoffs.append(row)
                rows.append(row)
            self.assertIs(battle.current_turn_unit(), actor)
            atomic_json(Path('outcome.json'), record)
            return handoffs

        def assert_pulses(handoffs, *, full_cycle):
            for row in handoffs:
                if full_cycle:
                    self.assertTrue(row['field_after'], '尚未经过三次施术者本人轮末，箭雨区不能到期')
                expected = damage if row['side'] != actor.player_id and row['field_before'] else 0
                self.assertAlmostEqual(row['hp_before'] - row['hp_after'], expected)

        first = cycle(1)
        for row in first:
            expected = damage if row['side'] != actor.player_id else 0
            self.assertAlmostEqual(row['hp_before'] - row['hp_after'], expected,
                                   msg='首个本人周期四名敌将各应触发一次箭雨，友方交班不触发')
        self.assertIn(field, battle.field_effects)
        self.assertEqual((skill.cooldown_remaining, skill.uses_this_battle), (2, 1))
        with self.assertRaises(core.ActionError):
            self.play(battle, cast)
        assert_pulses(cycle(2), full_cycle=True)
        self.assertEqual((skill.cooldown_remaining, skill.uses_this_battle), (1, 1))
        with self.assertRaises(core.ActionError):
            self.play(battle, cast)
        assert_pulses(cycle(3), full_cycle=False)
        self.assertNotIn(field, battle.field_effects)
        self.assertEqual((skill.cooldown_remaining, skill.uses_this_battle), (0, 1))

        before = witness.current_hp
        self.play(battle, cast)
        self.assertEqual((skill.cooldown_remaining, skill.uses_this_battle), (3, 2))
        self.assertAlmostEqual(before - witness.current_hp, damage)
        self.assertEqual(len([effect for effect in battle.field_effects if isinstance(effect, ArrowRainField)]), 1)
        atomic_json(Path('outcome.json'), record | dict(recast=cast, recast_hp=witness.current_hp))

    def slow_expires_on_the_wounded_units_next_own_turn_end(self):
        actor, friend, victim, rival = (create_hero(code, side) for code, side in
                                      (('excel_r167', 1), ('bard', 1), ('elite_soldier', 2), ('bard', 2)))
        victim.max_health = victim.current_hp = 8
        victim.base_stats.defense = 4
        victim.base_stats.speed = 4
        battle = self.make_board([(actor, 5, 5), (friend, 2, 6), (victim, 10, 6), (rival, 12, 5)],
                                 (actor, friend, victim, rival))
        cast = self.rain(actor)
        self.play(battle, cast)
        original_slow = victim.get_status('箭雨降速')
        self.assertIsNotNone(original_slow)
        self.assertEqual(victim.stat('speed'), 2)
        wounded_hp = victim.current_hp
        self.assertLess(wounded_hp, 8)
        self.end(battle, actor)
        self.assertIs(battle.current_turn_unit(), friend)
        self.assertIs(victim.get_status('箭雨降速'), original_slow)
        self.end(battle, friend)
        self.assertIs(battle.current_turn_unit(), victim)
        record = dict(cast=cast, third_party_end=self.end_action(friend), victim=victim.unit_id,
                      victim_hp_before_own_action=wounded_hp,
                      speed_after_third_party_end=victim.stat('speed'),
                      slow_after_third_party_end=victim.has_status('箭雨降速'))
        atomic_json(Path('outcome.json'), record)
        self.assertIs(victim.get_status('箭雨降速'), original_slow,
                      '箭王的队友先结束回合，不能提前移除受伤者本人的箭雨减速')
        self.assertEqual((victim.current_hp, victim.stat('speed')), (wounded_hp, 2))

        move = dict(type='move', unit_id=victim.unit_id, x=11, y=6)
        self.play(battle, move)
        self.assertEqual(victim.position, core.Position(11, 6))
        self.assertIs(victim.get_status('箭雨降速'), original_slow)
        self.end(battle, victim)
        self.assertIs(battle.current_turn_unit(), rival)
        self.assertFalse(victim.has_status('箭雨降速'))
        self.assertEqual((victim.current_hp, victim.stat('speed')), (wounded_hp, 4))
        atomic_json(Path('outcome.json'), record | dict(
            move_out=move, victim_turn_end=self.end_action(victim), victim_hp_after=wounded_hp,
            speed_after_victim_end=victim.stat('speed'), slow_after_victim_end=False,
        ))

    @staticmethod
    def end_action(unit):
        return dict(type='end_turn', unit_id=unit.unit_id)
