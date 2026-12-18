"""R231 Dragon Fire/True Eye formal chain, mark and AI integration."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.common import MagicImmunityStatus
from wujiang.tactical.heroes.crimson_savior_r231 import dragon_fire_points
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R231ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(two_enemies=False):
        opponents = ["elite_soldier", "elite_soldier"] if two_enemies else ["elite_soldier"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r231"], opponents)
        actor = next(iter(battle.player_units(1)))
        enemies = list(battle.player_units(2))
        actor.position = Position(3, 3)
        enemies[0].position = Position(6, 3)
        if two_enemies:
            enemies[1].position = Position(7, 3)
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 20
        battle.configure_turn_order([actor.unit_id] + [enemy.unit_id for enemy in enemies])
        battle.start_current_turn()
        cells = [Position(x, y) for y in (3, 4) for x in (6, 7)]
        return battle, actor, enemies, cells

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("focused chain failed to settle")

    @staticmethod
    def fire(battle, actor, cells):
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "crimson_dragon_fire",
                               "cells": [cell.to_dict() for cell in cells]})
        R231ConfirmedRules.settle(battle)

    def test_complete_kit_flying_and_public_gate(self):
        actor = create_hero("excel_r231", 1)
        self.assertEqual(set(actor.skill_map()), {
            "remote_dragon_breath", "light_wall", "knockback",
            "crimson_dragon_fire", "crimson_true_eye", "crimson_red_finger",
            "crimson_hexagram", "crimson_assistant_wind",
        })
        self.assertTrue(any(trait.name == "飞行" for trait in actor.traits))
        self.assertTrue(any(getattr(trait, "free_skills_ignore_magic_immunity", False)
                            for trait in actor.traits))
        self.assertTrue(any(entry["code"] == "excel_r231" for entry in list_heroes()))

    def test_area_hits_two_and_marks_in_separate_chain_windows(self):
        battle, actor, enemies, cells = self.board(two_enemies=True)
        fire = actor.get_skill("crimson_dragon_fire")
        preview = fire.preview(battle, actor)
        self.assertEqual(preview["selection"]["mode"], "pattern_cells")
        self.assertTrue(all(enemy.unit_id in preview["target_unit_ids"] for enemy in enemies))
        before = [enemy.current_hp for enemy in enemies]
        self.fire(battle, actor, cells)
        self.assertTrue(all(enemy.current_hp < hp for enemy, hp in zip(enemies, before)))
        self.assertEqual([dragon_fire_points(enemy) for enemy in enemies], [1, 1])
        self.assertGreaterEqual(sum("等待玩家 2 的连锁响应" in line for line in battle.logs), 2)

    def test_shield_blocks_first_damage_but_piercing_mark_survives(self):
        battle, actor, enemies, cells = self.board()
        target = enemies[0]
        target.shields = 1
        target.add_status(MagicImmunityStatus(), source=target)
        before = target.current_hp
        self.fire(battle, actor, cells)
        self.assertEqual(target.shields, 0)
        self.assertEqual(target.current_hp, before)
        self.assertEqual(dragon_fire_points(target), 1)
        self.assertEqual(target.get_status("龙火计数点").to_public_dict(battle)["points"], 1)

    def test_piercing_mark_breaks_remaining_shield_but_can_be_dodged(self):
        battle, actor, enemies, cells = self.board()
        target = enemies[0]
        target.shields = 2
        self.fire(battle, actor, cells)
        self.assertEqual(target.shields, 0)
        self.assertEqual(dragon_fire_points(target), 1)
        battle, actor, enemies, cells = self.board()
        target = enemies[0]
        target.shields = 1
        target.dodge_charges = 1
        self.fire(battle, actor, cells)
        self.assertEqual(target.shields, 0)
        self.assertEqual(target.dodge_charges, 0)
        self.assertEqual(dragon_fire_points(target), 0)

    def test_true_eye_uses_points_without_consuming_them_and_pierces(self):
        battle, actor, enemies, cells = self.board()
        target = enemies[0]
        self.fire(battle, actor, cells)
        mark = target.get_status("龙火计数点")
        mark.points = 3
        target.shields = 1
        target.dodge_charges = 1
        target.add_status(MagicImmunityStatus(), source=target)
        before = target.current_hp
        skill = actor.get_skill("crimson_true_eye")
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": skill.code, "target_unit_id": target.unit_id}
        self.assertIn(target.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action(payload)
        self.settle(battle)
        damage = battle.damage_rule.calculate_damage(3, target.stat("defense"))
        self.assertEqual(target.current_hp, before - damage)
        self.assertEqual(dragon_fire_points(target), 3)
        self.assertEqual(target.dodge_charges, 1)

    def test_player_and_three_ai_routes_avoid_empty_eye(self):
        battle, actor, enemies, cells = self.board(two_enemies=True)
        eye = actor.get_skill("crimson_true_eye")
        empty = {"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": eye.code, "target_unit_id": enemies[0].unit_id}
        self.assertLess(eye.ai_payload_value(battle, actor, empty), 0)
        self.fire(battle, actor, cells)
        for code in ("crimson_dragon_fire", "crimson_true_eye", "crimson_red_finger"):
            battle, actor, enemies, cells = self.board(two_enemies=True)
            if code == "crimson_true_eye":
                self.fire(battle, actor, cells)
                battle.perform_action({"type": "end_turn"})
                battle.perform_action({"type": "end_turn"})
                battle.perform_action({"type": "end_turn"})
            skill = actor.get_skill(code)
            action = next(row for row in battle.action_snapshot_for(actor)["actions"]
                          if row.get("code") == code)
            standard = build_skill_candidates(battle, actor, action,
                                              difficulty_profile("standard"), instant_only=False)
            self.assertTrue(standard, code)
            for payload in (max(standard, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload, code)
                self.assertTrue(skill.can_use(battle, actor, payload)[0], (code, payload))

    def test_red_finger_separate_piercing_seal_and_one_owner_turn(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r231"], ["excel_r231"])
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position = Position(3, 3)
        enemy.position = Position(5, 3)
        enemy.max_health = enemy.current_hp = 20
        enemy.shields = 2
        enemy.add_status(MagicImmunityStatus(), source=enemy)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        finger = actor.get_skill("crimson_red_finger")
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": finger.code,
                   "cells": [Position(x, 3).to_dict() for x in (4, 5, 6)]}
        self.assertTrue(finger.can_use(battle, actor, payload)[0])
        self.assertEqual(finger.preview(battle, actor)["selection"]["mode"], "pattern_cells")
        self.assertTrue(enemy.has_flying)
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 20)
        self.assertEqual(enemy.shields, 0)
        self.assertTrue(enemy.innate_traits_suppressed())
        self.assertFalse(enemy.has_flying)
        self.assertTrue(enemy.has_status("魔免（来自洗礼）"))
        self.assertFalse(enemy.get_skill("crimson_true_eye").ignores_magic_immunity_for_payload(
            battle, enemy, {}))
        self.assertTrue(any("【暗红一指】直接结算" in line for line in battle.logs))
        self.assertTrue(any("等待玩家 2 的连锁响应" in line for line in battle.logs))
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(enemy.innate_traits_suppressed())
        self.assertTrue(enemy.has_flying)


if __name__ == "__main__":
    unittest.main()
