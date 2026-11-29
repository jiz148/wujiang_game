"""R097's answered treasure ray and later throne summon."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill

import test_r097_partial as partial


class R097TreasureThrone(unittest.TestCase):
    def test_treasure_length_cost_piercing_and_ai(self):
        battle, actor, enemy = partial.R097ConfirmedRules.board()
        enemy.position = Position(5, 3)
        enemy.shields = 2
        skill = actor.get_skill("hero_king_treasure")
        cells = [Position(4, 3), Position(5, 3)]
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": skill.code,
                   "cells": [cell.to_dict() for cell in cells]}
        self.assertEqual(skill.mana_cost_for_payload(battle, actor, payload), 2)
        self.assertTrue(skill.can_use(battle, actor, payload)[0])
        self.assertFalse(skill.can_use(battle, actor, {
            **payload, "cells": [Position(4, 3).to_dict(), Position(5, 4).to_dict()]})[0])
        action = partial.R097ConfirmedRules.skill_action(battle, actor, skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(any(item.score > 0 for item in standard))
        for choice in (max(standard, key=lambda item: item.score).payload,
                       simple_skill(battle, actor, action),
                       tendency_skill(battle, actor, action)):
            self.assertIsNotNone(choice)
            self.assertTrue(skill.can_use(battle, actor, choice)[0])
        battle.perform_action(payload)
        partial.R097ConfirmedRules.settle(battle)
        self.assertEqual(actor.current_mana, 5)
        self.assertLess(enemy.current_hp, 10)
        self.assertEqual(enemy.total_shields(), 1)

    def test_throne_vertical_placement_and_chant_removes_skill(self):
        battle, actor, enemy = partial.R097ConfirmedRules.board()
        enemy.position = Position(7, 7)
        skill = actor.get_skill("hero_king_throne")
        self.assertTrue(skill.destinations(battle, actor))
        cell = next(cell for cell in skill.destinations(battle, actor)
                    if cell == Position(4, 4))
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": skill.code, "x": cell.x, "y": cell.y}
        self.assertTrue(skill.can_use(battle, actor, payload)[0])
        action = partial.R097ConfirmedRules.skill_action(battle, actor, skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for choice in (max(standard, key=lambda item: item.score).payload,
                       simple_skill(battle, actor, action),
                       tendency_skill(battle, actor, action)):
            self.assertIsNotNone(choice)
            self.assertTrue(skill.can_use(battle, actor, choice)[0])
        battle.perform_action(payload)
        throne = next(unit for unit in battle.all_units()
                      if unit.name == "王之座" and unit.summoner_id == actor.unit_id)
        self.assertEqual(set(battle.unit_cells(throne)),
                         {Position(4, 4), Position(4, 5)})
        self.assertTrue(throne.has_flying)
        self.assertTrue(throne.is_mount)
        self.assertEqual(tuple(throne.stat(name) for name in
                               ("attack", "defense", "speed", "attack_range")),
                         (4, 5, 7, 1))
        battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                               "x": 4, "y": 4})
        self.assertEqual(actor.mounted_on_unit_id, throne.unit_id)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        self.assertFalse(any(unit.name == "王之座" for unit in battle.all_units()))
        self.assertNotIn("hero_king_throne", actor.skill_map())


if __name__ == "__main__":
    unittest.main()
