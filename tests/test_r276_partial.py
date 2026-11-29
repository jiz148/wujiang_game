"""R276 greed cadence and complete source kit."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R276ConfirmedGreed(unittest.TestCase):
    @staticmethod
    def board():
        battle = create_battle(["excel_r276", "elite_soldier"],
                               ["elite_soldier", "elite_soldier"])
        goblin, ally = list(battle.player_units(1))
        enemy1, enemy2 = list(battle.player_units(2))
        goblin.position, ally.position = Position(2, 2), Position(1, 5)
        enemy1.position, enemy2.position = Position(7, 2), Position(7, 5)
        battle.configure_turn_order([goblin.unit_id, enemy1.unit_id,
                                     ally.unit_id, enemy2.unit_id])
        battle.start_current_turn()
        return battle, goblin, ally

    def test_exact_public_kit_and_player_preview(self):
        actor = create_hero("excel_r276", 1)
        self.assertIsNotNone(actor.get_skill("goblin_greed"))
        self.assertIsNotNone(actor.get_skill("fly_leap"))
        self.assertTrue(any(skill.name == "敷衍了事" for skill in actor.skills))
        self.assertTrue(any(skill.name == "求饶" for skill in actor.skills))
        self.assertTrue(any(skill.name == "哄骗" for skill in actor.skills))
        self.assertTrue(any(item["code"] == "excel_r276" for item in list_heroes()))
        battle, actor, _ = self.board()
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "goblin_greed")
        self.assertFalse(action["preview"]["requires_target"])
        self.assertIn(actor.unit_id, action["preview"]["target_unit_ids"])

    def test_three_real_moves_then_two_allied_turns_locked(self):
        battle, actor, _ = self.board()
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 3, "y": 2})
        self.assertEqual(actor.normal_move_actions_used, 1)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "goblin_greed"})
        self.assertEqual(actor.normal_move_actions_per_turn(), 3)
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 4, "y": 2})
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 5, "y": 2})
        self.assertEqual(actor.normal_move_actions_used, 3)
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(actor.normal_move_actions_per_turn(), 1)
        self.assertTrue(actor.cannot_move)
        self.assertEqual(actor.get_status("无谋的贪心禁移").remaining_allied_turns, 2)
        battle.perform_action({"type": "end_turn"})  # enemy 1
        self.assertEqual(actor.get_status("无谋的贪心禁移").remaining_allied_turns, 2)
        battle.perform_action({"type": "end_turn"})  # allied soldier: first allied turn
        self.assertEqual(actor.get_status("无谋的贪心禁移").remaining_allied_turns, 1)
        battle.perform_action({"type": "end_turn"})  # enemy 2
        self.assertTrue(actor.cannot_move)
        battle.perform_action({"type": "end_turn"})  # goblin: second allied turn
        self.assertFalse(actor.cannot_move)
        self.assertIsNone(actor.get_status("无谋的贪心禁移"))

    def test_three_ai_candidate_routes(self):
        battle, actor, _ = self.board()
        early_action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                            if item.get("code") == "goblin_greed")
        self.assertIsNone(simple_skill(battle, actor, early_action))
        self.assertIsNone(tendency_skill(battle, actor, early_action))
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 3, "y": 2})
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "goblin_greed")
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertTrue(candidates)
        for payload in (candidates[0].payload, simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(actor.get_skill("goblin_greed").can_use(battle, actor, payload)[0])


if __name__ == "__main__":
    unittest.main()
