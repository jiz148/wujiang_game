"""R193 Soul remains attached to a live recipient and stops acting for a destroyed body."""
from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SektoruSoulLifecycle(MirrorCommonAudit):
    def a_destroyed_buff_recipient_is_removed_from_the_live_battle(self):
        owner, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 5), (ally, 5, 5), (enemy, 6, 5)], (owner, enemy, ally))
        owner.current_mana = ally.current_mana = 0
        ally.current_hp = 0.25
        enemy.current_mana, enemy.base_stats.attack = 0, 8
        cast = self.skill(owner, 'gladiator_soul')
        self.play(board, cast)
        self.assertIsNotNone(ally.get_status('剑斗之魂'))
        self.assertIn(ally.unit_id, board.units)
        self.advance(board, enemy)
        strike = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        self.play(board, strike)
        self.assertNotIn(ally.unit_id, board.units)
        self.assertIn(ally.unit_id, {body.unit_id for body in board.destroyed_units})
        self.assertNotIn(ally.unit_id, [unit.unit_id for unit in board.effect_units_at_cells(
            owner.get_skill('gladiator_soul').affected_cells(board, owner, {}), ignore=owner)])
        atomic_json(Path('outcome.json'), dict(caster=cast, death=strike, ally_destroyed=True, active_recipient=False))
