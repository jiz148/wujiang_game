"""R175 confirmed point sword and form; unanswered name and shield stay hidden."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R175ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r175", "elite_soldier"], ["excel_r031"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r175")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(3, 4), Position(4, 3)
        actor.current_mana = 4
        ally.max_health = ally.current_hp = 20
        enemy.max_health = enemy.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    @staticmethod
    def cast(battle, actor):
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_victory_sword"})

    def test_exact_full_kit_and_public_gate(self):
        actor = create_hero("excel_r175", 1)
        self.assertIn("hope_victory_sword", actor.skill_map())
        self.assertIn("hope_ultimate", actor.skill_map())
        self.assertEqual(10, len(actor.skills))
        self.assertTrue(all(name in {skill.name for skill in actor.skills}
                            for name in ("奇异盾", "霍普闪光", "电光皇。霍普")))
        self.assertTrue(any(item["code"] == "excel_r175" for item in list_heroes()))

    def test_formal_cast_gains_resources_and_hits_both_teams_with_chain(self):
        battle, actor, ally, enemy = self.board()
        self.cast(battle, actor)
        self.settle(battle)
        self.assertEqual((actor.mana_points, actor.current_mana), (1, 5))
        self.assertLess(ally.current_hp, 20)
        self.assertLess(enemy.current_hp, 20)
        self.assertTrue(any("等待玩家 2 的连锁响应" in line for line in battle.logs))
        self.assertFalse(actor.get_skill("hope_victory_sword").can_use(battle, actor)[0])
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
            self.settle(battle)
        self.assertTrue(actor.get_skill("hope_victory_sword").can_use(battle, actor)[0])

    def test_enemy_moving_away_in_chain_avoids_followup(self):
        battle, actor, _, enemy = self.board()
        self.cast(battle, actor)
        self.assertIsNotNone(battle.pending_chain)
        enemy.position = Position(9, 9)
        self.settle(battle)
        self.assertEqual(20, enemy.current_hp)
        self.assertEqual(1, actor.mana_points)

    def test_preview_and_three_ai_routes(self):
        battle, actor, ally, enemy = self.board()
        ally.position = Position(10, 10)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "hope_victory_sword")
        self.assertFalse(action["preview"]["requires_target"])
        self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertTrue(candidates)
        skill = actor.get_skill("hope_victory_sword")
        for payload in (max(candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual("hope_victory_sword", payload["skill_code"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_ai_values_ally_damage_and_resource_gain(self):
        battle, actor, ally, enemy = self.board()
        skill = actor.get_skill("hope_victory_sword")
        positive = skill.ai_payload_value(battle, actor, {})
        enemy.position = Position(10, 10)
        actor.mana_points = 10
        actor.current_mana = actor.max_mana()
        negative = skill.ai_payload_value(battle, actor, {})
        self.assertGreater(positive, negative)
        self.assertLess(negative, 0)


if __name__ == "__main__":
    unittest.main()
