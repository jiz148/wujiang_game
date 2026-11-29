"""R114 answered meteor, per-two-cell clones and phantom preservation."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill

import test_r114_partial as partial


class R114Completion(unittest.TestCase):
    def test_meteor_starts_in_current_range_and_hits_selected_six_cells(self):
        battle, actor, enemy = partial.R114ConfirmedRules.board()
        enemy.position = Position(6, 2)
        enemy.max_health = enemy.current_hp = 20
        meteor = actor.get_skill("star_meteor")
        pattern = [Position(x, 2) for x in range(2, 8)]
        self.assertIn(pattern, meteor.patterns(battle, actor))
        self.assertFalse(meteor.can_use(battle, actor, {
            "cells": [Position(x, 0).to_dict() for x in range(2, 8)]})[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": meteor.code,
                               "cells": [cell.to_dict() for cell in pattern]})
        partial.R114ConfirmedRules.settle(battle)
        self.assertLess(enemy.current_hp, 20)
        self.assertEqual(actor.current_mana, 4)

    def test_meteor_player_preview_and_three_ai_routes(self):
        battle, actor, enemy = partial.R114ConfirmedRules.board()
        enemy.position = Position(6, 2)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "star_meteor")
        self.assertEqual(action["preview"]["selection"]["mode"], "pattern_cells")
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertTrue(any(item.score > 0 for item in candidates))
        for payload in (max(candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(actor.get_skill("star_meteor").can_use(battle, actor, payload)[0])
                battle.build_queued_action(payload)

    def test_meteor_keeps_legal_fallback_without_profitable_line(self):
        battle, actor, enemy = partial.R114ConfirmedRules.board()
        enemy.position = Position(0, 0)
        skill = actor.get_skill("star_meteor")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        fallback = skill.ai_candidate_payloads(type("Context", (), {
            "battle": battle, "actor": actor, "action": action})())
        self.assertEqual(len(fallback), 1)
        self.assertTrue(skill.can_use(battle, actor, fallback[0])[0])
        self.assertFalse(skill.ai_effective_enemy_impact(battle, actor, fallback[0]))

    @staticmethod
    def dragon_with_clones():
        battle, actor, enemy = partial.R114ConfirmedRules.board()
        actor.position = Position(0, 0)
        enemy.position = Position(7, 7)
        actor.mana_points = 5
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "star_cosmic_dragon"})
        battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                               "x": 6, "y": 0,
                               "path": [{"x": x, "y": 0} for x in range(1, 7)]})
        return battle, actor, enemy

    def test_six_step_move_leaves_three_clones_then_enemy_turn_clears(self):
        battle, actor, enemy = self.dragon_with_clones()
        clones = [unit for unit in battle.all_units() if unit.is_clone]
        self.assertEqual(len(clones), 3)
        self.assertEqual({unit.position for unit in [actor, *clones]},
                         {Position(x, 0) for x in (0, 2, 4, 6)})
        self.assertTrue(all(unit.summoner_id == actor.unit_id for unit in clones))
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(sum(unit.is_clone for unit in battle.all_units()), 3)
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(sum(unit.is_clone for unit in battle.all_units()), 0)

    def test_clone_expiry_survives_form_removal(self):
        battle, actor, enemy = self.dragon_with_clones()
        actor.remove_status(actor.get_status("宇宙飞龙。星辰"), battle)
        self.assertEqual(sum(unit.is_clone for unit in battle.all_units()), 3)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(sum(unit.is_clone for unit in battle.all_units()), 0)

    def test_phantom_preserves_clones_for_three_owner_rounds(self):
        battle, actor, enemy = self.dragon_with_clones()
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "star_phantom_dragon")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(any(item.score > 0 for item in standard))
        for route in (simple_skill, tendency_skill):
            self.assertEqual(route(battle, actor, action)["skill_code"], "star_phantom_dragon")
        battle.perform_action(max(standard, key=lambda item: item.score).payload)
        for _ in range(2):
            battle.perform_action({"type": "end_turn"})
            battle.perform_action({"type": "end_turn"})
            self.assertEqual(sum(unit.is_clone for unit in battle.all_units()), 3)
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(actor.has_status("幻影巨龙。星辰"))
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(sum(unit.is_clone for unit in battle.all_units()), 0)


if __name__ == "__main__":
    unittest.main()
