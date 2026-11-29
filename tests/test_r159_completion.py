"""R159 locked source rules, player choices and all three AI routes."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, StatusEffect
from wujiang.tactical.heroes.mr_s_completion import MrSStoryBreakField
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R159Completion(unittest.TestCase):
    @staticmethod
    def board(*, ally=False):
        team = ["excel_r159", "elite_soldier"] if ally else ["excel_r159"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(team, ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r159")
        friendly = next((unit for unit in battle.player_units(1) if unit is not actor), None)
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(5, 3)
        if friendly is not None:
            friendly.position = Position(2, 3)
        battle.configure_turn_order([actor.unit_id, *( [friendly.unit_id] if friendly else []), enemy.unit_id])
        battle.start_current_turn()
        return battle, actor, friendly, enemy

    @staticmethod
    def settle(battle):
        for _ in range(24):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("S先生的连锁未在有界次数内结束")

    def test_exact_kit_is_public_and_player_selections(self):
        actor = create_hero("excel_r159", 1)
        self.assertEqual(["r159_coincidence", "r159_substitute", "r159_guidance",
                          "r159_story_break"], [skill.code for skill in actor.skills])
        self.assertIn("excel_r159", {entry["code"] for entry in list_heroes()})
        battle, actor, _, enemy = self.board()
        self.assertEqual("option", actor.get_skill("r159_coincidence").preview(
            battle, actor)["selection"]["mode"])
        guide = actor.get_skill("r159_guidance").preview(battle, actor)
        self.assertEqual("unit_cell", guide["selection"]["mode"])
        self.assertIn(enemy.unit_id, guide["target_unit_ids"])
        self.assertEqual("option", actor.get_skill("r159_story_break").preview(
            battle, actor)["selection"]["mode"])

    def test_guidance_pierces_magic_and_moves_selected_unit(self):
        battle, actor, _, enemy = self.board()
        enemy.magic_immunity = True
        enemy.shields = 1
        payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": "r159_guidance",
                   "target_unit_id": enemy.unit_id, "x": 7, "y": 3}
        self.assertTrue(actor.get_skill("r159_guidance").can_use(battle, actor, payload)[0])
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(Position(7, 3), enemy.position)
        self.assertEqual(0, enemy.total_shields())
        self.assertEqual(1, actor.get_skill("r159_guidance").uses_this_turn)

    def test_guidance_preview_does_not_expose_hidden_occupancy(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r159"], ["elite_soldier", "elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        target, hidden = list(battle.player_units(2))
        actor.position, target.position, hidden.position = (Position(3, 3), Position(5, 3),
                                                            Position(7, 3))
        hidden.cannot_be_targeted = True
        skill = actor.get_skill("r159_guidance")
        preview = skill.preview(battle, actor)
        self.assertNotIn(hidden.unit_id, preview["target_unit_ids"])
        target_options = next(entry for entry in preview["selection"]["candidates"]
                              if entry["id"] == target.unit_id)
        self.assertIn({"x": 7, "y": 3}, target_options["cells"])
        self.assertNotIn(Position(7, 3), skill.landings(
            battle, actor, target, observer_view=False))

    def test_story_break_blocks_basic_attack_move_and_same_name_skill(self):
        for command in ("attack", "move", "skill", "skill:Story Break"):
            with self.subTest(command=command):
                battle, actor, _, enemy = self.board()
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": "r159_story_break", "option_code": command}
                battle.perform_action(payload)
                self.settle(battle)
                field = next(effect for effect in battle.field_effects
                             if isinstance(effect, MrSStoryBreakField))
                if command == "attack":
                    self.assertFalse(battle.basic_attack_resource_allowed(actor, {})[0])
                elif command == "move":
                    action = next(entry for entry in battle.action_snapshot_for(actor)["actions"]
                                  if entry["code"] == "move")
                    self.assertFalse(action["available"])
                elif command == "skill":
                    self.assertFalse(actor.get_skill("r159_guidance").can_use(battle, actor)[0])
                else:
                    self.assertFalse(actor.get_skill("r159_story_break").can_use(battle, actor)[0])
                    self.assertTrue(actor.get_skill("r159_guidance").can_use(battle, actor)[0])
                field.on_turn_start(battle, actor)
                self.assertNotIn(field, battle.field_effects)

    def test_substitute_prompts_and_sacrifices_only_chosen_ally(self):
        battle, actor, friendly, enemy = self.board(ally=True)
        enemy.position = Position(4, 3)
        actor.current_hp = 0.5
        actor.current_mana = 0
        actor.add_status(StatusEffect("替身清除测试", duration=2), source=enemy)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                               "target_unit_id": actor.unit_id})
        for _ in range(12):
            if battle.pending_damage_choice is not None or battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual("optional_unit_selection", prompt["kind"])
        self.assertIn(friendly.unit_id, prompt["options"])
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": friendly.unit_id})
        self.assertTrue(actor.alive)
        self.assertFalse(friendly.alive)
        self.assertEqual(actor.max_health, actor.current_hp)
        self.assertEqual(actor.max_mana(), actor.current_mana)
        self.assertFalse(actor.has_status("替身清除测试"))

    def test_coincidence_forces_enemy_move_on_s_turn_with_own_quota(self):
        battle, actor, _, enemy = self.board()
        choices = actor.get_skill("r159_coincidence").choices(battle, actor)
        selected = next((target, inner) for target, inner, _ in choices
                        if target is enemy and inner["type"] == "move")
        target, inner = selected
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": "r159_coincidence", "target_unit_id": target.unit_id,
                   "option_code": actor.get_skill("r159_coincidence").option_code(inner)}
        before = enemy.position
        battle.perform_action(payload)
        self.settle(battle)
        self.assertNotEqual(before, enemy.position)
        self.assertEqual(1, enemy.normal_move_actions_used)

    def test_coincidence_order_is_unchainable_but_forced_friendly_hit_can_chain(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r159"], ["elite_soldier", "elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        caster, victim = list(battle.player_units(2))
        actor.position, caster.position, victim.position = (
            Position(3, 3), Position(5, 3), Position(6, 3))
        battle.configure_turn_order([actor.unit_id, caster.unit_id, victim.unit_id])
        battle.start_current_turn()
        cells = next(pattern for pattern in caster.get_skill("machine_gun").patterns(battle, caster)
                     if victim.position in pattern and actor.position not in pattern)
        inner = {"type": "skill", "unit_id": caster.unit_id, "skill_code": "machine_gun",
                 "cells": [cell.to_dict() for cell in cells]}
        coincidence = actor.get_skill("r159_coincidence")
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": coincidence.code, "target_unit_id": caster.unit_id,
                   "option_code": coincidence.option_code(inner)}
        with mock.patch.object(coincidence, "selected", return_value=(caster, inner)):
            battle.perform_action(payload)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(caster.unit_id, battle.pending_chain.queued_action.actor_id)
        self.assertEqual(actor.player_id, battle.pending_chain.queued_action.source_player_id)
        self.assertEqual("machine_gun", battle.pending_chain.queued_action.payload["skill_code"])
        self.assertIn(victim.unit_id, battle.pending_chain.queued_action.target_unit_ids)
        self.assertIn(victim.unit_id, battle.pending_chain.pending_reactor_ids)

    def test_three_ai_routes_offer_legal_decisions(self):
        for code in ("r159_coincidence", "r159_guidance", "r159_story_break"):
            with self.subTest(code=code):
                battle, actor, _, enemy = self.board()
                action = next(entry for entry in battle.action_snapshot_for(actor)["actions"]
                              if entry.get("code") == code)
                standard = build_skill_candidates(battle, actor, action,
                                                  difficulty_profile("standard"), instant_only=False)
                self.assertTrue(standard)
                for payload in (max(standard, key=lambda item: item.score).payload,
                                simple_skill(battle, actor, action),
                                tendency_skill(battle, actor, action)):
                    self.assertIsNotNone(payload)
                    self.assertTrue(actor.get_skill(code).can_use(battle, actor, payload)[0],
                                    (code, payload))


if __name__ == "__main__":
    unittest.main()
