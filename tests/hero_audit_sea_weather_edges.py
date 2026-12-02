"""Formal R176 weather settlement at the power threshold and across summons."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.mechanics.water_weather import WaterWeatherField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.sea_emperor import SeaSpineFish
from wujiang.tools.ai_stress import atomic_json


class SeaWeatherEdges(MirrorCommonAudit):
    def original_power_and_summon_source_determine_real_sea_damage(self):
        actor = create_hero('excel_r176', 1)
        wood_root = create_hero('bard', 1)
        target = create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (wood_root, 9, 5), (target, 11, 5)], (actor, target))
        target.current_hp = target.max_health = 12
        target.current_mana = 0
        target.base_stats.defense = 3
        self.play(board, self.skill(actor, 'sea_spine_fish', x=6, y=5))
        water_family = next(unit for unit in board.all_units() if unit.summoner_id == actor.unit_id)
        water_family.attribute = '木'
        wood_family = SeaSpineFish(1)
        board.summon_unit(wood_family, Position(8, 5), summoner=wood_root)
        self.assertEqual((water_family.attribute, actor.attribute, wood_family.attribute, wood_root.attribute),
                         ('木', '水', '水', '木'))
        self.assertEqual((water_family.stat('speed'), wood_family.stat('speed')), (4, 4))

        def actual_loss(source, power, *, tags=None):
            before = target.current_hp
            board.queue_area_damage_effect(actor=source, display_name='天气威力对照', cells=[target.position],
                                           attack_power=power, tags=tags)
            board.advance_followup_actions()
            self.settle(board)
            self.assertFalse(board.pending_followup_actions)
            return before - target.current_hp

        board.add_field_effect(WaterWeatherField('暴雨', [wood_root.position], duration=5), source=actor)
        rain_before_sea = actual_loss(wood_root, 1.5, tags={'fire'})
        self.play(board, self.skill(actor, 'atlantis'))
        self.assertTrue(board.unit_in_weather('暴雨', wood_root) and board.unit_in_weather('大海', wood_root))
        self.assertEqual((water_family.stat('speed'), wood_family.stat('speed')), (5, 4))
        self.assertTrue(board.unit_passes_through_units(water_family))
        self.assertFalse(board.unit_passes_through_units(wood_family))
        cases = [(wood_family, 0.5, round(2 ** -3.5, 4)), (wood_family, 1, 0.0),
                 (wood_family, 2, 0.125), (water_family, 1, 0.25)]
        actual = [actual_loss(source, power) for source, power, _ in cases]
        after_both = actual_loss(wood_root, 1.5, tags={'fire'})
        atomic_json(Path('outcome.json'), dict(damage=actual, rain_only=rain_before_sea, rain_and_sea=after_both))
        for result, (_, _, expected) in zip(actual, cases):
            self.assertAlmostEqual(result, expected)
        self.assertAlmostEqual(rain_before_sea, round(2 ** -3.5, 4))
        self.assertEqual(after_both, 0)
