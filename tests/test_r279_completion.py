"""R279 answered tax and begging behavior while final move timing is pending."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.ai_policy import object_owned_optional_choice
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import build_reaction_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_reaction
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_reaction


class R279Completion(unittest.TestCase):
    @staticmethod
    def board(enemy_code="excel_r289"):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r279", enemy_code)
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(5, 3)
        enemy.max_health = enemy.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_damage_choice is not None:
                prompt = battle.pending_damage_choice
                battle.perform_action({"type": "damage_choice", "unit_id": prompt["unit_id"],
                                       "target_unit_id": "decline"})
                continue
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R279 chain did not settle")

    def test_tax_origin_only_once_even_when_crossing_aura(self):
        battle, actor, enemy = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "goblin_emperor_tax"})
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "move", "unit_id": enemy.unit_id, "x": 6, "y": 3})
        self.assertEqual(enemy.current_hp, 10)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "move", "unit_id": enemy.unit_id, "x": 5, "y": 3})
        self.assertEqual(enemy.current_hp, 10)

    def test_tax_and_custody_mutually_exclusive_and_three_ai_routes(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "goblin_emperor_tax")
                self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
                if route == "standard":
                    candidates = build_skill_candidates(battle, actor, action,
                                                         difficulty_profile("standard"), instant_only=False)
                    self.assertTrue(candidates)
                    payload = max(candidates, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                battle.perform_action(payload)
                self.assertTrue(actor.has_status("通行税"))
                self.assertFalse(actor.get_skill("goblin_emperor_custody").can_use(battle, actor)[0])

    def test_beg_refunds_attack_and_blocks_only_this_recipient(self):
        battle, actor, enemy = self.board("elite_soldier")
        enemy.position = Position(4, 3)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                               "target_unit_id": actor.unit_id})
        self.assertIn("goblin_emperor_beg", [option.action_code
                      for option in battle.pending_chain.options_by_unit[actor.unit_id]])
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_emperor_beg"})
        self.settle(battle)
        self.assertEqual((actor.current_hp, enemy.attacks_used), (1, 0))
        self.assertTrue(actor.has_status("求饶保护"))
        self.assertFalse(battle.attack_target_allowed(enemy, actor)[0])
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(actor.has_status("求饶保护"))

    def test_beg_grants_optional_immediate_enemy_turn_move(self):
        battle, actor, enemy = self.board("elite_soldier")
        enemy.position = Position(4, 3)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                               "target_unit_id": actor.unit_id})
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_emperor_beg"})
        prompt = battle.pending_damage_choice
        self.assertEqual(prompt["kind"], "optional_placement")
        selected = object_owned_optional_choice(battle, actor, prompt)
        self.assertIn(selected, prompt["options"])
        start = actor.position
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": selected})
        self.settle(battle)
        self.assertEqual(battle.active_player, 2)
        self.assertNotEqual(actor.position, start)
        self.assertEqual(actor.normal_move_actions_used, 0)

    def test_beg_refunds_skill_mana_uses_and_cooldown(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(4, 3)
        enemy.current_mana = 3
        skill = enemy.get_skill("meteor_swallow")
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": skill.code, "target_unit_id": actor.unit_id,
                               "choice_code": "paid"})
        self.assertEqual((enemy.current_mana, skill.uses_this_battle), (2, 1))
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_emperor_beg"})
        self.settle(battle)
        self.assertEqual((actor.current_hp, enemy.current_mana), (1, 3))
        self.assertEqual((skill.uses_this_turn, skill.uses_this_battle,
                          skill.cooldown_remaining), (0, 0, 0))

    def test_beg_restores_a_previously_ready_skill_cooldown(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(4, 3)
        skill = enemy.get_skill("meteor_contract")
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": skill.code, "target_unit_id": actor.unit_id,
                               "choice_code": "0"})
        self.assertEqual(skill.cooldown_remaining, 2)
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_emperor_beg"})
        self.settle(battle)
        self.assertEqual((actor.current_hp, skill.uses_this_battle,
                          skill.cooldown_remaining), (1, 0, 0))

    def test_beg_keeps_other_area_recipients_in_original_attack(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=2):
            battle = create_battle(["excel_r279", "elite_soldier"], ["excel_r140"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r279")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = (
            Position(4, 3), Position(4, 4), Position(3, 3))
        actor.max_health = actor.current_hp = 10
        ally.max_health = ally.current_hp = 10
        battle.configure_turn_order([enemy.unit_id, actor.unit_id, ally.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                               "cells": [Position(4, 3).to_dict()]})
        self.assertIn("goblin_emperor_beg", [option.action_code for option
                      in battle.pending_chain.options_by_unit[actor.unit_id]])
        while battle.pending_chain.current_unit_id() != actor.unit_id:
            battle.perform_action({"type": "chain_skip"})
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_emperor_beg"})
        self.settle(battle)
        self.assertEqual(actor.current_hp, 10)
        self.assertLess(ally.current_hp, 10)
        self.assertEqual(enemy.attacks_used, 0)

    def test_three_ai_routes_formally_react_with_beg(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board("elite_soldier")
                enemy.position = Position(4, 3)
                battle.perform_action({"type": "end_turn"})
                battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                                       "target_unit_id": actor.unit_id})
                queued = battle.pending_chain.queued_action
                option = next(item.to_public_dict()
                              for item in battle.pending_chain.options_by_unit[actor.unit_id]
                              if item.action_code == "goblin_emperor_beg")
                if route == "standard":
                    candidates = build_reaction_candidates(
                        battle, actor, queued, option, difficulty_profile("standard"))
                    self.assertTrue(candidates)
                    payload = max(candidates, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_reaction(battle, actor, [option], "simple")
                else:
                    payload = tendency_reaction(battle, actor, [option], "tendency")
                self.assertEqual(payload["action_code"], "goblin_emperor_beg")
                battle.perform_action(payload)
                self.settle(battle)
                self.assertEqual(actor.current_hp, 1)
