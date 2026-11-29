"""R084 confirmed large drain, next-turn intimidation and used-passive seal."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.yokai_descendant import YokaiPassiveSealStatus
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R084ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r084", "excel_r031")
        actor = next(unit for unit in battle.player_units(1) if not unit.is_summon)
        enemy = next(unit for unit in battle.player_units(2) if not unit.is_summon)
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        enemy.max_health = enemy.current_hp = 10
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(16):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R084 连锁未在16次选择内完成")

    def test_exact_completed_kit_is_public(self):
        actor = create_hero("excel_r084", 1)
        self.assertEqual([skill.code for skill in actor.skills if skill.code.startswith("yokai_")],
                         ["yokai_large_drain", "yokai_move", "yokai_transform", "yokai_stab",
                          "yokai_intimidate", "yokai_passive_seal", "yokai_night_parade"])
        self.assertTrue(any(entry["code"] == "excel_r084" for entry in list_heroes()))

    def test_large_drain_adds_one_range_and_formally_transfers_one_mana(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(5, 3)
        actor.current_mana = 3
        skill = actor.get_skill("yokai_large_drain")
        self.assertEqual(skill.direct_unit_target_range(battle, actor), 2)
        self.assertIn(enemy.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for candidate in (max(standard, key=lambda item: item.score).payload,
                          simple_skill(battle, actor, action),
                          tendency_skill(battle, actor, action)):
            self.assertIsNotNone(candidate)
            self.assertEqual(candidate["target_unit_id"], enemy.unit_id)
        before = enemy.current_mana
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertEqual(enemy.current_mana, before - 1)
        self.assertEqual(actor.current_mana, 4)

    def test_intimidation_only_blocks_next_owner_turn(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("yokai_intimidate")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": enemy.unit_id})
        self.settle(battle)
        status = enemy.get_status("妖之恐吓")
        self.assertIsNotNone(status)
        self.assertFalse(status.active)
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(battle.active_turn_unit_id, enemy.unit_id)
        self.assertTrue(status.active)
        allowed, _ = battle.basic_attack_resource_allowed(enemy,
                                                            {"type": "attack", "unit_id": enemy.unit_id})
        self.assertFalse(allowed)
        allowed, reason = enemy.get_skill("natsume_wind_word").can_use(battle, enemy)
        self.assertFalse(allowed)
        self.assertIn("恐吓", reason)
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(enemy.has_status("妖之恐吓"))

    def test_intimidation_is_blocked_by_ordinary_shield(self):
        battle, actor, enemy = self.board()
        enemy.shields = 1
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "yokai_intimidate",
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 0)
        self.assertFalse(enemy.has_status("妖之恐吓"))

    def test_passive_seal_only_names_used_passive_and_pierces_shield(self):
        battle, actor, enemy = self.board()
        passive = enemy.get_skill("natsume_wind_wall")
        passive.uses_this_turn = 1
        passive._uses_turn_number = battle.turn_number
        enemy.shields = 1
        skill = actor.get_skill("yokai_passive_seal")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": enemy.unit_id})
        self.settle(battle)
        status = enemy.get_status("秘术。印")
        self.assertIsInstance(status, YokaiPassiveSealStatus)
        self.assertEqual(status.codes, {passive.code})
        self.assertEqual(enemy.total_shields(), 0)
        self.assertTrue(status.blocks_skill_use(battle, enemy, passive)[0])
        self.assertFalse(status.blocks_skill_use(battle, enemy,
                                                enemy.get_skill("natsume_wind_word"))[0])
        for _ in range(3):
            status.on_owner_turn_end(battle)
        self.assertNotIn(status, enemy.statuses)

    def test_player_and_three_ai_routes_select_legal_control_targets(self):
        battle, actor, enemy = self.board()
        passive = enemy.get_skill("natsume_wind_wall")
        passive.uses_this_turn = 1
        passive._uses_turn_number = battle.turn_number
        for code in ("yokai_intimidate", "yokai_passive_seal"):
            skill = actor.get_skill(code)
            self.assertIn(enemy.unit_id, skill.preview(battle, actor)["target_unit_ids"])
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item.get("code") == code)
            standard = build_skill_candidates(battle, actor, action,
                                              difficulty_profile("standard"), instant_only=False)
            self.assertTrue(standard)
            for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload)
                self.assertEqual(payload["target_unit_id"], enemy.unit_id)
                self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_confirmed_enemy_hero_kill_resets_only_used_ultimates(self):
        battle, actor, enemy = self.board()
        enemy.current_hp = 0.25
        spent = actor.get_skill("yokai_intimidate")
        spent.is_ultimate = True
        spent.uses_this_battle = 1
        spent.cooldown_remaining = 3
        unused = actor.get_skill("yokai_passive_seal")
        unused.is_ultimate = True
        unused.cooldown_remaining = 2
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertFalse(enemy.alive)
        self.assertEqual((spent.uses_this_battle, spent.cooldown_remaining), (0, 0))
        self.assertEqual(unused.cooldown_remaining, 2)
        self.assertTrue(any("重置大招" in line for line in battle.logs))


if __name__ == "__main__":
    unittest.main()
