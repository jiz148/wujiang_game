"""R156 confirmed nondamage control, while its other rules remain hidden."""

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


class R156ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r156", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(5, 3)
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(16):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R156 chain did not settle")

    def test_answered_kit_is_exact_and_public(self):
        actor = create_hero("excel_r156", 1)
        self.assertEqual([skill.code for skill in actor.skills if skill.code.startswith("hisoka_")],
                         ["hisoka_stick", "hisoka_poker_bomb", "hisoka_thread",
                          "hisoka_naraka", "hisoka_circus_mirage"])
        self.assertEqual(1, len(actor.traits))
        self.assertTrue(any(entry["code"] == "excel_r156" for entry in list_heroes()))

    def test_sticky_range_six_formal_hit_and_three_owner_turns(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("hisoka_stick")
        enemy.position = Position(9, 3)
        self.assertIn(enemy.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        enemy.position = Position(10, 3)
        self.assertNotIn(enemy.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        enemy.position = Position(5, 3)
        before_hp = enemy.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertEqual(enemy.current_hp, before_hp)
        self.assertTrue(enemy.cannot_move)
        status = enemy.get_status("粘着力封锁")
        self.assertIsNotNone(status)
        for remaining in (2, 1):
            battle.perform_action({"type": "end_turn"})
            battle.perform_action({"type": "end_turn"})
            self.assertEqual(status.duration, remaining)
            self.assertTrue(enemy.cannot_move)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(enemy.cannot_move)

    def test_poker_bomb_blocks_only_passive_until_target_turn_start(self):
        battle, actor, enemy = self.board()
        passive = enemy.get_skill("natsume_wind_wall")
        active = enemy.get_skill("natsume_wind_word")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hisoka_poker_bomb",
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        status = enemy.get_status("扑克炸弹封被动")
        self.assertIsNotNone(status)
        self.assertTrue(status.blocks_skill_use(battle, enemy, passive)[0])
        self.assertFalse(status.blocks_skill_use(battle, enemy, active)[0])
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.assertIsNone(battle.pending_chain)
        self.assertTrue(any("没有可用的更快连锁" in line for line in battle.logs))
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(battle.active_turn_unit_id, enemy.unit_id)
        self.assertFalse(enemy.has_status("扑克炸弹封被动"))

    def test_normal_shield_prevents_sticky_control(self):
        battle, actor, enemy = self.board()
        enemy.shields = 1
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hisoka_stick", "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertFalse(enemy.cannot_move)
        self.assertEqual(enemy.current_hp, enemy.max_health)

    def test_player_preview_and_three_ai_routes(self):
        battle, actor, enemy = self.board()
        for code in ("hisoka_stick", "hisoka_poker_bomb"):
            skill = actor.get_skill(code)
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item.get("code") == code)
            self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
            standard = build_skill_candidates(battle, actor, action,
                                              difficulty_profile("standard"), instant_only=False)
            self.assertTrue(standard)
            for payload in (max(standard, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload)
                self.assertEqual(payload["target_unit_id"], enemy.unit_id)
                self.assertTrue(skill.can_use(battle, actor, payload)[0])


if __name__ == "__main__":
    unittest.main()
