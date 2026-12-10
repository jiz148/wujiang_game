"""Exact five-step landing boundary on an open board."""
import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class DrillChoice(unittest.TestCase):
    def five_steps_required(self):
        battle = core.Battle(width=15, height=12)
        actor, enemy = create_hero('excel_r043', 1), create_hero('elite_soldier', 2)
        origin = core.Position(2, 2)
        battle.add_unit(actor, origin)
        battle.add_unit(enemy, core.Position(11, 8))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='drill_underground'))
        battle.perform_action(dict(type='end_turn', unit_id=actor.unit_id))
        prompt = battle.pending_damage_choice
        self.assertEqual(prompt['unit_id'], actor.unit_id)
        self.assertIn('7,2', prompt['options'])
        self.assertIn('3,2', prompt['options'])
        self.assertNotIn('8,2', prompt['options'])
        self.assertTrue(all(max(abs(int(x) - origin.x), abs(int(y) - origin.y)) <= 5
                            for x, y in (cell.split(',') for cell in prompt['options'])))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='8,2'))
        self.assertEqual(actor.position, origin)
        battle.perform_action(dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='7,2'))
        self.assertEqual(actor.position, core.Position(7, 2))
