"""R297 answered-rule scenarios through public declarations and AI entry points."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.sand_king_r297 import SandKingVoidFlow
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from test_r297_partial import R297ConfirmedRules


class R297Completion(unittest.TestCase):
    board = staticmethod(R297ConfirmedRules.board)
    settle = staticmethod(R297ConfirmedRules.settle)

    def test_full_exact_kit_and_player_selection_protocol(self):
        king = create_hero("excel_r297", 1)
        self.assertEqual(set(king.skill_map()), {
            "shensu", "pierce", "protection", "sand_king_gust",
            "sand_king_inducement", "sand_king_void_flow", "sand_king_same_travel",
        })
        battle, king, _, enemies = self.board()
        induce = king.get_skill("sand_king_inducement").preview(battle, king)
        self.assertEqual(induce["selection"]["mode"], "unit_path")
        self.assertEqual(induce["selection"]["max_steps"], 4)
        self.assertIn(enemies[0].unit_id, induce["target_unit_ids"])
        flow = king.get_skill("sand_king_void_flow").preview(battle, king)
        self.assertEqual(flow["selection"]["mode"], "pattern_cells")
        self.assertTrue(flow["selection"]["patterns"])
        for pattern in flow["selection"]["patterns"]:
            self.assertEqual(len(pattern), 25)
            self.assertFalse(set((cell["x"], cell["y"]) for cell in pattern)
                             & set((body.x, body.y) for body in battle.unit_cells(king)))

    def test_inducement_exact_four_step_path_and_invalid_path(self):
        battle, king, _, enemies = self.board()
        target = enemies[0]
        path = [Position(6, 2), Position(5, 2), Position(4, 2), Position(4, 3)]
        payload = {"type": "skill", "unit_id": king.unit_id,
                   "skill_code": "sand_king_inducement",
                   "target_unit_id": target.unit_id,
                   "path": [cell.to_dict() for cell in path]}
        skill = king.get_skill("sand_king_inducement")
        self.assertTrue(skill.can_use(battle, king, payload)[0])
        self.assertFalse(skill.can_use(battle, king, {**payload, "path": payload["path"][:3]})[0])
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(target.position, path[-1])
        self.assertEqual(target.current_hp, target.max_health)

    def test_void_flow_fixed_area_four_owner_turns_and_nonstacking_drain(self):
        battle, king, _, enemies = self.board()
        target = enemies[0]
        skill = king.get_skill("sand_king_void_flow")
        pattern = next(pattern for pattern in skill.patterns(battle, king)
                       if target.position in pattern)
        payload = {"type": "skill", "unit_id": king.unit_id,
                   "skill_code": skill.code, "cells": [cell.to_dict() for cell in pattern]}
        self.assertTrue(skill.can_use(battle, king, payload)[0])
        battle.perform_action(payload)
        self.settle(battle)
        self.assertTrue(target.has_status("虚无沙流禁移"))
        self.assertTrue(target.cannot_move)
        field = next(effect for effect in battle.field_effects
                     if isinstance(effect, SandKingVoidFlow))
        original = set(field.cells)
        king.position = Position(9, 9)
        self.assertEqual(set(field.affected_cells(battle)), original)
        king.position = Position(2, 2)
        aura = next(trait for trait in king.traits if trait.name == "沙王周围吸魔")
        aura.on_any_turn_end(battle, king.player_id)
        field.on_any_turn_end(battle, king.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual(target.current_mana, 1)
        self.assertEqual(field.remaining_owner_turns, 3)
        field.remaining_owner_turns = 1
        target.current_mana = 2
        aura._processed_turn_by_target.clear()
        battle.turn_number += 1
        field.on_any_turn_end(battle, king.player_id)
        self.assertNotIn(field, battle.field_effects)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual(target.current_mana, 1)

    def test_same_travel_no_damage_piercing_and_nonchain_death(self):
        battle, king, _, enemies = self.board()
        target = enemies[0]
        target.position = Position(4, 2)
        target.max_health = target.current_hp = 30
        target.shields = 1
        payload = {"type": "skill", "unit_id": king.unit_id,
                   "skill_code": "sand_king_same_travel", "target_unit_id": target.unit_id}
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(target.current_hp, 30)
        self.assertEqual(target.shields, 0)
        self.assertTrue(target.has_status("沙王记数点"))
        target.shields = 1
        king.current_hp = 1
        battle.resolve_damage(DamageContext(source=target, target=king, attack_power=0, raw_damage=20,
                                            is_skill=True, action_name="测试攻击"))
        battle.cleanup_dead_units()
        self.assertFalse(king.alive)
        self.assertTrue(target.alive)  # Ordinary shield stops the unchainable reprisal.
        self.assertEqual(target.shields, 0)
        self.assertIsNone(battle.pending_chain)
        battle, king, _, enemies = self.board()
        target = enemies[0]
        target.position = Position(4, 2)
        target.max_health = target.current_hp = 30
        battle.perform_action({"type": "skill", "unit_id": king.unit_id,
                               "skill_code": "sand_king_same_travel",
                               "target_unit_id": target.unit_id})
        self.settle(battle)
        king.current_hp = 1
        battle.resolve_damage(DamageContext(source=target, target=king, attack_power=0,
                                            raw_damage=20, is_skill=True,
                                            action_name="测试攻击"))
        self.assertFalse(target.alive)
        self.assertIsNone(battle.pending_chain)

    def test_three_ai_routes_supply_complete_payloads(self):
        for code in ("sand_king_inducement", "sand_king_void_flow", "sand_king_same_travel"):
            for route in ("standard", "simple", "tendency"):
                battle, king, ally, enemies = self.board()
                ally.position = Position(11, 11)
                enemies[0].position = Position(5, 2)
                action = next(row for row in battle.action_snapshot_for(king)["actions"]
                              if row.get("code") == code)
                skill = king.get_skill(code)
                if route == "standard":
                    choices = build_skill_candidates(battle, king, action,
                                                      difficulty_profile("standard"), instant_only=False)
                    self.assertTrue(choices, code)
                    candidate = max(choices, key=lambda item: item.score).payload
                elif route == "simple":
                    candidate = simple_skill(battle, king, action)
                else:
                    candidate = tendency_skill(battle, king, action)
                self.assertIsNotNone(candidate, (code, route))
                self.assertTrue(skill.can_use(battle, king, candidate)[0], (code, route, candidate))
                before = {unit.unit_id: unit.position for unit in enemies}
                battle.perform_action(candidate)
                self.settle(battle)
                if code == "sand_king_inducement":
                    self.assertNotEqual(battle.units[candidate["target_unit_id"]].position,
                                        before[candidate["target_unit_id"]])
                elif code == "sand_king_void_flow":
                    self.assertTrue(any(isinstance(effect, SandKingVoidFlow)
                                        for effect in battle.field_effects))
                else:
                    self.assertTrue(battle.units[candidate["target_unit_id"]].has_status("沙王记数点"))


if __name__ == "__main__":
    unittest.main()
