"""Formal settlement of the clipped Hell Slash near the board edge."""

import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class MagicWarriorSlashEdge(unittest.TestCase):
    def clipped_ray_and_magic_immunity(self):
        battle = core.Battle(width=7, height=7)
        actor = create_hero('excel_r158', 1)
        immune, target, outside = (create_hero('elite_soldier', 2) for _ in range(3))
        pieces = [(actor, 3, 3), (immune, 1, 3), (target, 0, 3), (outside, 2, 4)]
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit, _, _ in pieces])
        battle.start_battle()
        immune.magic_immunity = True
        for unit in (immune, target, outside):
            unit.base_stats.defense = 3
            unit.current_hp = unit.max_health = 12
        west = [dict(x=x, y=3) for x in (2, 1, 0)]
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='hell_slash', cells=west))
        while battle.pending_chain is not None:
            battle.perform_action({'type': 'chain_skip'})
        self.assertEqual((immune.current_hp, target.current_hp, outside.current_hp), (12, 11.5, 12))
        self.assertEqual(actor.get_skill('hell_slash').uses_this_battle, 1)
