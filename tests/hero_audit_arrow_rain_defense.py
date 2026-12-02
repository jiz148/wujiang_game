"""Arrow Rain damage, the minimum speed and defenses in the same declared area."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ArrowRainDefense(MirrorCommonAudit):
    def actual_damage_slows_to_one_and_a_new_tick_refreshes_the_status(self):
        actor = create_hero('excel_r167', 1)
        victim, immune, friend = (create_hero('elite_soldier', side) for side in (2, 2, 1))
        battle = self.make_board([(actor, 5, 5), (victim, 10, 6), (immune, 9, 6), (friend, 8, 6)],
                                 (actor, victim))
        for unit in (victim, immune, friend):
            unit.current_hp = unit.max_health = 8
            unit.base_stats.defense, unit.base_stats.speed = 4, 2
        immune.magic_immunity = True
        immune.shields = 1
        cast = self.skill(actor, 'arrow_rain', cells=[dict(x=x, y=y) for x in (8, 9, 10) for y in (5, 6, 7)])
        self.play(battle, cast)
        old = victim.get_status('箭雨降速')
        self.assertIsNotNone(old)
        self.assertEqual((victim.current_hp, victim.stat('speed')), (7.5, 1))
        self.assertEqual((friend.current_hp, friend.stat('speed')), (7.5, 1))
        self.assertEqual((immune.current_hp, immune.total_shields(), immune.stat('speed'),
                          immune.has_status('箭雨降速')), (8, 1, 2, False))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), victim)
        self.assertIs(victim.get_status('箭雨降速'), old)
        self.play(battle, {'type': 'end_turn'})
        renewed = victim.get_status('箭雨降速')
        self.assertIsNot(renewed, old)
        self.assertEqual([status for status in victim.statuses if status.name == '箭雨降速'], [renewed])
        self.assertEqual((victim.current_hp, victim.stat('speed'), immune.current_hp), (7, 1, 8))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), victim)
        move = dict(type='move', unit_id=victim.unit_id, x=11, y=6)
        self.play(battle, move)
        self.assertEqual(victim.position, core.Position(11, 6))
        self.play(battle, {'type': 'end_turn'})
        self.assertEqual((victim.current_hp, victim.stat('speed'), victim.has_status('箭雨降速')), (7, 2, False))
        atomic_json(Path('outcome.json'), dict(cast=cast, move=move, victim_hp=victim.current_hp,
                    victim_final_speed=victim.stat('speed'), immune_hp=immune.current_hp,
                    immune_slowed=immune.has_status('箭雨降速'), friend_hp=friend.current_hp))
