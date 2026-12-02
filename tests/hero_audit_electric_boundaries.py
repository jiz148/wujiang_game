"""Defense, status refresh and independent-turn edges for R166."""

from pathlib import Path

from hero_audit_electric_common import ElectricCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.mechanics.electric_wind import ElectricWindStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ElectricBoundariesAudit(ElectricCommonAudit):
    def shields_and_magic_immunity_stop_wind_and_speed_never_falls_below_one(self):
        actor = create_hero('excel_r166', 1)
        shielded, immune, slow = (create_hero('elite_soldier', 2) for _ in range(3))
        battle = self.make_board([(actor, 3, 5), (shielded, 6, 4), (immune, 6, 5), (slow, 6, 6)],
                                 (actor, shielded))
        for unit in (shielded, immune, slow):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense = 4
        shielded.shields = immune.shields = 1
        immune.magic_immunity = True
        slow.base_stats.speed = 1
        self.play(battle, dict(type='move', unit_id=actor.unit_id, x=5, y=5))
        cast = self.skill(actor, 'electric_wind', cells=[dict(x=x, y=y) for x in (6, 7) for y in (4, 5, 6)])
        self.play(battle, cast)
        self.assertEqual((shielded.current_hp, shielded.total_shields(), shielded.has_status('电风')), (8, 0, False))
        self.assertEqual((immune.current_hp, immune.total_shields(), immune.has_status('电风')), (8, 1, False))
        self.assertEqual((slow.current_hp, slow.stat('speed'), slow.get_status('电风').duration), (7.75, 1, 2))
        self.assertEqual((actor.current_mana, actor.get_skill('electric_wind').uses_this_turn), (4, 1))
        atomic_json(Path('outcome.json'), dict(cast=cast, shielded_hp=shielded.current_hp, immune_hp=immune.current_hp,
                    slow_hp=slow.current_hp, slow_speed=slow.stat('speed')))

    def a_new_wind_refreshes_the_old_status_without_double_slowing(self):
        first, second = (create_hero('excel_r166', 1) for _ in range(2))
        victim = create_hero('elite_soldier', 2)
        battle = self.make_board([(first, 3, 5), (second, 6, 9), (victim, 6, 5)], (first, victim, second))
        victim.current_hp = victim.max_health = 8
        victim.base_stats.speed, victim.base_stats.defense = 3, 4
        self.play(battle, dict(type='move', unit_id=first.unit_id, x=5, y=5))
        east = self.skill(first, 'electric_wind', cells=[dict(x=x, y=y) for x in (6, 7) for y in (4, 5, 6)])
        self.play(battle, east)
        original = victim.get_status('电风')
        self.assertEqual((victim.current_hp, original.duration, victim.stat('speed')), (7.75, 2, 2))
        self.advance(battle, second)
        self.assertEqual((victim.current_hp, original.duration, victim.stat('speed')), (7.75, 1, 2))
        self.play(battle, dict(type='move', unit_id=second.unit_id, x=6, y=7))
        north = self.skill(second, 'electric_wind', cells=[dict(x=x, y=y) for x in (5, 6, 7) for y in (5, 6)])
        self.play(battle, north)
        replacement = victim.get_status('电风')
        self.assertIsNot(replacement, original)
        self.assertEqual([status for status in victim.statuses if status.name == '电风'], [replacement])
        self.assertEqual((victim.current_hp, replacement.duration, victim.stat('speed')), (7.5, 2, 2))
        atomic_json(Path('outcome.json'), dict(first=east, second=north, hp=victim.current_hp,
                    speed=victim.stat('speed'), duration=replacement.duration))

    def a_sealed_source_cannot_automatically_cast_but_can_attack(self):
        actor, victim = (create_hero(code, side) for code, side in (('excel_r166', 1), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 5, 5), (victim, 7, 5)], (victim, actor))
        victim.current_hp = victim.max_health = 8
        victim.base_stats.defense = 4
        actor.add_status(ElectricWindStatus())
        self.advance(battle, actor)
        self.assertEqual((victim.current_hp, actor.current_mana, actor.get_skill('electric_wind').uses_this_battle), (8, 4, 0))
        self.assertFalse(victim.has_status('电风'))
        self.assertTrue(actor.has_status('电风'))
        unavailable = self.skill(actor, 'electric_wind', cells=[dict(x=x, y=y) for x in (6, 7) for y in (4, 5, 6)])
        with self.assertRaisesRegex(core.ActionError, '电风状态'):
            battle.perform_action(unavailable)
        self.play(battle, dict(type='attack', unit_id=actor.unit_id, target_unit_id=victim.unit_id))
        self.assertLess(victim.current_hp, 8)
        self.assertFalse(victim.has_status('电风'))
        atomic_json(Path('outcome.json'), dict(sealed_source=actor.unit_id, target=victim.unit_id,
                    hp_after_basic=victim.current_hp, paid_mana=actor.current_mana))

    def protection_cannot_be_paid_twice_in_one_attacker_turn(self):
        actor, enemy = (create_hero(code, side) for code, side in (('excel_r166', 1), ('bard', 2)))
        enemy.base_attack_actions_per_turn = 3
        battle = self.make_board([(actor, 4, 5), (enemy, 7, 5)], (enemy, actor))
        actor.current_mana = 3
        actor.current_hp = actor.max_health = 8
        attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id)
        protection = dict(type='chain_react', unit_id=actor.unit_id, action_code='protection')
        battle.perform_action(attack)
        self.play(battle, protection)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (8, 2, 1))
        self.play(battle, attack)
        self.assertEqual((actor.current_hp, actor.current_mana, actor.total_shields()), (8, 2, 0))
        battle.perform_action(attack)
        options = (battle.reaction_snapshot_for(actor)['actions'] if battle.pending_chain is not None else [])
        self.assertNotIn('protection', [option['action_code'] for option in options])
        self.settle(battle)
        self.assertLess(actor.current_hp, 8)
        self.assertEqual((actor.current_mana, actor.get_skill('protection').uses_this_battle), (2, 1))
        atomic_json(Path('outcome.json'), dict(attack=attack, protection=protection, final_hp=actor.current_hp,
                    mana=actor.current_mana, eligible_reactions=options))
