"""R097 EA delayed, permanent loss of area and bodies."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.common import PassiveEvasionSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill

import test_r097_partial as partial


class R097EA(unittest.TestCase):
    @staticmethod
    def board():
        battle, actor, enemy = partial.R097ConfirmedRules.board()
        enemy.position = Position(7, 7)
        reserve = create_hero("elite_soldier", 2)
        battle.add_unit(reserve, Position(0, 0))
        return battle, actor, enemy, reserve

    def test_declared_area_erases_current_occupants_next_owner_turn(self):
        battle, actor, enemy, reserve = self.board()
        skill = actor.get_skill("hero_king_ea")
        if "evasion" not in enemy.skill_map():
            enemy.skills.append(PassiveEvasionSkill().bind(enemy))
        enemy.current_mana = 2
        self.assertFalse(skill.directly_damages_on_use())
        self.assertIn("没有伤害", skill.description)
        cells = next(cells for cells in skill.patterns(battle, actor)
                     if enemy.position in cells
                     and actor.position not in cells
                     and reserve.position not in cells)
        action = partial.R097ConfirmedRules.skill_action(battle, actor, skill.code)
        self.assertEqual(action["preview"]["selection"]["mode"], "pattern_cells")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(any(item.score > 0 for item in standard))
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        cast = {"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                "cells": [cell.to_dict() for cell in cells]}
        self.assertFalse(battle.build_queued_action(cast).target_unit_ids)
        battle.perform_action(cast)
        self.assertIsNone(battle.pending_chain)
        partial.R097ConfirmedRules.settle(battle)
        field = next(effect for effect in battle.field_effects if effect.name == "EA消失区域")
        self.assertFalse(field.active)
        self.assertTrue(enemy.alive)
        self.assertEqual(enemy.current_hp, enemy.max_health)
        battle.perform_action({"type": "end_turn"})
        self.assertTrue(enemy.alive)
        battle.perform_action({"type": "end_turn"})
        self.assertIsNotNone(battle.pending_chain)
        partial.R097ConfirmedRules.settle(battle)
        self.assertTrue(field.active)
        self.assertFalse(enemy.alive)
        self.assertNotIn(enemy.unit_id, battle.units)
        self.assertNotIn(enemy, battle.destroyed_units)
        self.assertIn(enemy, battle.erased_units)
        self.assertEqual(battle.destroyed_hero_count(), 1)
        self.assertFalse(battle.unit_entry_allowed(enemy)[0])
        self.assertFalse(battle.can_place_unit(create_hero("elite_soldier", 2),
                                               enemy.last_position))
        flier = create_hero("excel_r114", 2)
        flier.has_flying = True
        self.assertFalse(battle.can_traverse_position(flier, enemy.last_position,
                                                      ignore_units=True))
        from wujiang.tactical.heroes.mechanics.terrain_helpers import _destroy_terrain_in_cells

        _destroy_terrain_in_cells(battle, reserve, [enemy.last_position], "劈山斧")
        self.assertIn((enemy.last_position.x, enemy.last_position.y), battle.blocked_cells)
        with self.assertRaises(ActionError):
            battle.add_unit(enemy, Position(0, 1))
        self.assertTrue(reserve.alive)


if __name__ == "__main__":
    unittest.main()
