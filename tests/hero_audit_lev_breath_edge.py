"""The clipped remote Dragon Breath resolves only the retained board cells."""

import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class LevBreathEdge(unittest.TestCase):
    def clips_at_board_edge(self):
        battle = core.Battle(width=7, height=7)
        lev = create_hero('excel_r157', 1)
        target, outsider = (create_hero('elite_soldier', 2) for _ in range(2))
        pieces = [(lev, 1, 3), (target, 0, 3), (outsider, 2, 5)]
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit, _, _ in pieces])
        battle.start_battle()
        lev.current_mana = 2
        target.max_health = target.current_hp = 12
        outsider.max_health = outsider.current_hp = 12

        def action(x):
            return dict(type='skill', unit_id=lev.unit_id, skill_code='remote_dragon_breath',
                        cells=[dict(x=x, y=3), dict(x=x, y=4)])

        with self.assertRaises(core.ActionError):
            battle.perform_action(action(2))
        self.assertEqual(lev.current_mana, 2)
        damage = battle.damage_rule.calculate_damage(lev.stat('attack'), target.stat('defense'))
        battle.perform_action(action(0))
        while battle.pending_chain is not None:
            battle.perform_action({'type': 'chain_skip'})
        self.assertGreater(damage, 0)
        self.assertEqual((target.current_hp, outsider.current_hp, lev.current_mana), (12 - damage, 12, 0))
