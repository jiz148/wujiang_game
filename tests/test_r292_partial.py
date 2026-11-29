"""Focused confirmed R292 sanctuary and shared laser behavior."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.mechanics.frost_weather import FrostWeatherEffect
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R292ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r292"], ["elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(1, 2), Position(3, 2)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_exact_confirmed_kit_and_public_roster(self):
        actor = create_hero("excel_r292", 1)
        self.assertEqual((4, 1, 4, 1, 5), tuple(actor.stat(name) for name in
                         ("attack", "defense", "speed", "attack_range", "mana")))
        self.assertEqual({"evasion", "shensu", "split", "dragon_breath",
                          "hysterical_god_wind", "hysterical_heaven_wrath",
                          "hysterical_heaven_fire", "laser_eye"},
                         set(actor.skill_map()))
        self.assertTrue(actor.has_flying)
        self.assertTrue(any(item["code"] == "excel_r292" for item in list_heroes()))

    def test_sanctuary_adds_move_and_actual_move_resets_only_turn_uses(self):
        battle, actor, _ = self.board()
        laser = actor.get_skill("laser_eye")
        self.assertEqual(1, actor.normal_move_actions_per_turn())
        battle.add_field_effect(SimpleGlobalWeatherEffect("天空圣域"), source=actor)
        self.assertEqual(2, actor.normal_move_actions_per_turn())
        laser.uses_this_turn = laser.uses_this_battle = 1
        laser.cooldown_remaining = 2
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 2, "y": 2})
        self.settle(battle)
        self.assertEqual(Position(2, 2), actor.position)
        self.assertEqual(0, laser.uses_this_turn)
        self.assertEqual(1, laser.uses_this_battle)
        self.assertEqual(2, laser.cooldown_remaining)
        self.assertEqual(1, actor.normal_move_actions_used)
        self.assertEqual(2, actor.normal_move_actions_per_turn())

    def test_without_sanctuary_movement_does_not_reset(self):
        battle, actor, _ = self.board()
        laser = actor.get_skill("laser_eye")
        laser.uses_this_turn = 1
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 2, "y": 2})
        self.settle(battle)
        self.assertEqual(1, laser.uses_this_turn)

    def test_actual_laser_cast_can_be_reused_after_sanctuary_move(self):
        battle, actor, enemy = self.board()
        battle.add_field_effect(SimpleGlobalWeatherEffect("天空圣域"), source=actor)
        laser = actor.get_skill("laser_eye")
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": laser.code, "target_unit_id": enemy.unit_id}
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(1, laser.uses_this_turn)
        self.assertFalse(laser.can_use(battle, actor, payload)[0])
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 2, "y": 2})
        self.settle(battle)
        self.assertTrue(laser.can_use(battle, actor, payload)[0])
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(1, laser.uses_this_turn)
        self.assertEqual(2, laser.uses_this_battle)

    def test_laser_preview_three_ai_routes_and_formal_first_blocker(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("laser_eye")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertTrue(candidates)
        for payload in (max(candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(enemy.unit_id, payload["target_unit_id"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertGreater(enemy.position.x, 3)

    def test_dragon_breath_paid_and_free_have_distinct_cost_and_damage(self):
        outcomes = {}
        for mode in ("paid", "free"):
            battle, actor, enemy = self.board()
            enemy.base_stats.defense = 4
            enemy.max_health = enemy.current_hp = 10
            skill = actor.get_skill("dragon_breath")
            cells = next(pattern for pattern in skill.patterns(battle, actor)
                         if enemy.position in pattern)
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": skill.code, "choice_code": mode,
                       "cells": [cell.to_dict() for cell in cells]}
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
            mana_before = actor.current_mana
            battle.perform_action(payload)
            self.settle(battle)
            outcomes[mode] = (mana_before - actor.current_mana,
                              10 - enemy.current_hp, skill.uses_this_turn)
        self.assertEqual((2, 0.5, 1), outcomes["paid"])
        self.assertEqual((0, 0.25, 1), outcomes["free"])

    def test_low_mana_free_mode_is_visible_and_all_three_ai_routes_choose_it(self):
        battle, actor, enemy = self.board()
        actor.current_mana = 0
        skill = actor.get_skill("dragon_breath")
        self.assertTrue(skill.can_use(battle, actor, {})[0])
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertTrue(action["available"])
        selection = action["preview"]["selection"]
        self.assertEqual("choice_pattern", selection["mode"])
        self.assertEqual({"paid", "free"}, {choice["code"] for choice in selection["choices"]})
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertTrue(candidates)
        self.assertEqual({"free"}, {item.payload["choice_code"] for item in candidates})
        for payload in (max(candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual("free", payload["choice_code"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_free_mode_keeps_weather_mana_modifier_and_rejects_conflicting_choice(self):
        battle, actor, _ = self.board()
        skill = actor.get_skill("dragon_breath")
        battle.add_field_effect(FrostWeatherEffect(), source=actor)
        self.assertEqual(1, skill.mana_cost_for_payload(battle, actor, {"choice_code": "free"}))
        labels = [choice["label"] for choice in skill.preview(battle, actor)["selection"]["choices"]]
        self.assertIn("费3魔", labels[0])
        self.assertIn("现费1魔", labels[1])
        self.assertFalse(skill.can_use(battle, actor,
                         {"choice_code": "paid", "free_cast": True})[0])

    def test_ai_prefers_free_when_paid_and_free_deal_equal_damage(self):
        battle, actor, _ = self.board()
        skill = actor.get_skill("dragon_breath")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertEqual("free", max(candidates, key=lambda item: item.score).payload["choice_code"])
        self.assertEqual("free", simple_skill(battle, actor, action)["choice_code"])
        self.assertEqual("free", tendency_skill(battle, actor, action)["choice_code"])

    def test_ai_prefers_paid_when_damage_gain_is_worth_mana(self):
        battle, actor, enemy = self.board()
        enemy.base_stats.defense = 4
        enemy.current_hp = 0.4  # Paid mode kills; free mode leaves the target alive.
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "dragon_breath")
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertEqual("paid", max(candidates, key=lambda item: item.score).payload["choice_code"])
        self.assertEqual("paid", simple_skill(battle, actor, action)["choice_code"])
        self.assertEqual("paid", tendency_skill(battle, actor, action)["choice_code"])


if __name__ == "__main__":
    unittest.main()
