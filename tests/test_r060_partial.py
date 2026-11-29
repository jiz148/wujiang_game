"""R060 answered rules and retained focused behavior checks."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_attack_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _attack_payload as simple_attack
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _attack as tendency_attack
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R060ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(*, two_enemies=False):
        enemy_codes = ["excel_r031", "elite_soldier"] if two_enemies else ["excel_r031"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r060"], enemy_codes)
        actor = next(unit for unit in battle.player_units(1) if not unit.is_summon)
        enemies = [unit for unit in battle.player_units(2) if not unit.is_summon]
        actor.position = Position(3, 3)
        enemies[0].position = Position(4, 3)
        enemies[0].max_health = enemies[0].current_hp = 10
        if two_enemies:
            enemies[1].position = Position(4, 4)
            enemies[1].max_health = enemies[1].current_hp = 10
        return battle, actor, enemies

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R060 连锁未在20次选择内完成")

    def test_exact_kit_and_public_roster(self):
        actor = create_hero("excel_r060", 1)
        self.assertEqual((actor.current_mana, actor.max_mana()), (9, 9))
        self.assertEqual([skill.code for skill in actor.skills if skill.code.startswith("abyss_")],
                         ["abyss_black_hole", "abyss_arcane_void", "abyss_shadow_shift"])
        self.assertTrue(any(entry["code"] == "excel_r060" for entry in list_heroes()))

    def test_square_attack_preview_and_formal_two_recipients(self):
        battle, actor, enemies = self.board(two_enemies=True)
        enemies[1].position = Position(2, 3)
        preview = next(item["preview"] for item in battle.action_snapshot_for(actor)["actions"]
                       if item.get("code") == "attack")
        self.assertEqual(preview["selection"]["mode"], "pattern_cells")
        anchors = [Position(4, 2), Position(1, 2)]
        self.assertTrue(all(anchor.to_dict() in preview["cells"] for anchor in anchors))
        self.assertEqual(preview["selection"]["required_cells"], 2)
        snapshot = battle.action_snapshot_for(actor)
        attack_action = next(item for item in snapshot["actions"] if item.get("code") == "attack")
        standard = build_attack_candidates(battle, actor, attack_action,
                                           difficulty_profile("standard"))
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_attack(battle, actor, snapshot),
                        tendency_attack(battle, actor, snapshot)):
            self.assertIsNotNone(payload)
            self.assertIn("cells", payload)
            self.assertEqual(len(payload["cells"]), 2)
        before = [enemy.current_hp for enemy in enemies]
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "cells": [anchor.to_dict() for anchor in anchors]})
        self.settle(battle)
        self.assertTrue(all(enemy.current_hp < hp for enemy, hp in zip(enemies, before)))
        self.assertGreaterEqual(sum("放弃了连锁" in line for line in battle.logs), 2)

    def test_arcane_void_pierces_shield_drains_mana_and_has_three_ai_routes(self):
        battle, actor, enemies = self.board()
        enemy = enemies[0]
        skill = actor.get_skill("abyss_arcane_void")
        actor.current_mana = 7
        enemy.shields = 1
        before = enemy.current_mana
        preview = skill.preview(battle, actor)
        self.assertIn(enemy.unit_id, preview["target_unit_ids"])
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 0)
        self.assertEqual(enemy.current_mana, before - 1)
        self.assertEqual(actor.current_mana, 8)
        self.assertEqual(enemy.current_hp, enemy.max_health)
        self.assertTrue(any("贯穿并打碎" in line for line in battle.logs))

    def test_arcane_void_magic_immunity_prevents_mana_loss(self):
        battle, actor, enemies = self.board()
        enemy = enemies[0]
        enemy.magic_immunity = True
        before = enemy.current_mana
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "abyss_arcane_void"})
        self.settle(battle)
        self.assertEqual(enemy.current_mana, before)

    def test_arcane_void_only_resolves_declared_targets_still_in_area(self):
        battle, actor, enemies = self.board(two_enemies=True)
        entrant = create_hero("elite_soldier", 2)
        battle.add_unit(entrant, Position(8, 8))
        enemies[1].shields = 1
        entrant.shields = 1
        before_mana = enemies[0].current_mana
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "abyss_arcane_void"})
        self.assertIsNotNone(battle.pending_chain)
        enemies[1].position = Position(9, 9)
        entrant.position = Position(4, 4)
        self.settle(battle)
        self.assertEqual(enemies[0].current_mana, before_mana - 1)
        self.assertEqual(enemies[1].total_shields(), 1)
        self.assertEqual(entrant.total_shields(), 1)

    def test_shadow_shift_selects_legal_landing_and_ends_turn(self):
        battle, actor, enemies = self.board()
        skill = actor.get_skill("abyss_shadow_shift")
        actor.current_mana = 1
        actor.position = Position(1, 1)
        landing = next(cell for cell in skill.landings(battle, actor)
                       if len(battle.find_path(actor, cell, max_distance=5)) == 6)
        self.assertIn(landing.to_dict(), skill.preview(battle, actor)["cells"])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": landing.x, "y": landing.y})
        self.settle(battle)
        self.assertEqual(actor.position, landing)
        self.assertEqual(actor.current_mana, 5)
        self.assertEqual(battle.active_turn_unit_id, enemies[0].unit_id)

    def test_shadow_shift_three_ai_routes_and_movement_lock(self):
        battle, actor, _ = self.board()
        actor.current_mana = 1
        skill = actor.get_skill("abyss_shadow_shift")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        actor.cannot_move = True
        self.assertFalse(skill.preview(battle, actor)["cells"])
        self.assertFalse(skill.can_use(battle, actor)[0])


if __name__ == "__main__":
    unittest.main()
