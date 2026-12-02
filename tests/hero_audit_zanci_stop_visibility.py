"""Keep the time-stop area selectable without exposing the hidden occupant."""

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.zanci import ZanciTimeStopField


class ZanciStopVisibility(MirrorCommonAudit):
    def a_hidden_enemy_does_not_leak_through_the_time_stop_preview(self):
        actor, enemy = create_hero('excel_r178', 1), create_hero('excel_r145', 2)
        board = Battle(width=12, height=12)
        board.add_unit(actor, Position(5, 5))
        board.add_unit(enemy, Position(7, 5))
        board.configure_turn_order([enemy.unit_id, actor.unit_id])
        board.start_battle()
        self.play(board, self.skill(enemy, 'stealth'))
        self.assertTrue(enemy.is_stealthed())
        self.advance(board, actor)
        board.add_field_effect(SimpleGlobalWeatherEffect('紫炎的霞城', marker='霞'), source=actor)
        skill = actor.get_skill('zanci_time_stop')
        preview = skill.preview(board, actor)
        self.assertIn(enemy.position.to_dict(), preview['cells'])
        self.assertNotIn(enemy.unit_id, preview['target_unit_ids'])
        east = next(area for area in skill.patterns(board, actor) if Position(11, 5) in area)
        self.play(board, self.skill(actor, skill.code, cells=[point.to_dict() for point in east]))
        self.assertTrue(enemy.is_stealthed())
        self.assertTrue(any(isinstance(effect, ZanciTimeStopField) and enemy.position in effect.affected_cells(board)
                            for effect in board.field_effects))
