"""R140 selected vacuum area, retained copies and free-mana release."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R140Completion(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r140", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, actor, enemy

    @staticmethod
    def area(vacuum, battle, actor, target):
        return next(cells for cells in vacuum.patterns(battle, actor)
                    if any(cell in battle.unit_cells(target) for cell in cells))

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        assert battle.pending_chain is None

    def capture(self, battle, actor, enemy):
        vacuum = actor.get_skill("xiaoyue_vacuum")
        area = self.area(vacuum, battle, actor, enemy)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": vacuum.code,
                               "cells": [cell.to_dict() for cell in area]})
        self.settle(battle)
        return actor.get_skill("xiaoyue_release")

    def test_vacuum_copies_enemy_actives_without_removing_originals(self):
        battle, actor, enemy = self.board()
        original = set(enemy.skill_map())
        release = self.capture(battle, actor, enemy)
        self.assertIn((enemy.unit_id, "shensu"), release.stored_definitions)
        self.assertEqual(set(enemy.skill_map()), original)
        self.assertTrue(release.can_use(battle, actor)[0])

    def test_release_formal_cast_is_free_and_counts_one_of_five(self):
        battle, actor, enemy = self.board()
        release = self.capture(battle, actor, enemy)
        before = actor.current_mana
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": release.code,
                               "target_unit_id": enemy.unit_id,
                               "mimic_skill_code": "shensu",
                               "copied_payload": {"type": "skill", "unit_id": actor.unit_id,
                                                  "skill_code": "shensu"}})
        self.settle(battle)
        self.assertEqual(actor.current_mana, before)
        self.assertEqual(release.uses_this_turn, 1)
        self.assertEqual(release.borrowed["shensu"].uses_this_turn, 1)

    def test_copy_expires_at_next_owner_turn_end(self):
        battle, actor, enemy = self.board()
        release = self.capture(battle, actor, enemy)
        battle.perform_action({"type": "end_turn"})
        self.assertTrue(release.stored_definitions)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(release.stored_definitions)

    def test_piercing_vacuum_consumes_shield_and_still_stores(self):
        battle, actor, enemy = self.board()
        enemy.shields = 1
        release = self.capture(battle, actor, enemy)
        self.assertEqual(enemy.total_shields(), 0)
        self.assertIn((enemy.unit_id, "shensu"), release.stored_definitions)

    def test_stored_copy_survives_source_removal(self):
        battle, actor, enemy = self.board()
        release = self.capture(battle, actor, enemy)
        enemy.alive = False
        battle.remove_unit(enemy)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == release.code)
        self.assertTrue(action["available"])
        self.assertIn(enemy.unit_id,
                      [entry["unit_id"] for entry in action["preview"]["selection"]["targets"]])
        self.assertTrue(release.can_use(battle, actor, {
            "target_unit_id": enemy.unit_id, "mimic_skill_code": "shensu",
            "copied_payload": {"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "shensu"},
        })[0])

    def test_clipped_five_by_ten_and_five_use_cap(self):
        battle, actor, enemy = self.board()
        vacuum = actor.get_skill("xiaoyue_vacuum")
        self.assertTrue(any(0 < len(cells) < 50 for cells in vacuum.patterns(battle, actor)))
        release = self.capture(battle, actor, enemy)
        release.uses_this_turn = 5
        self.assertFalse(release.can_use(battle, actor)[0])

    def test_three_ai_routes_formally_cast_stored_skill(self):
        for ai_route in ("standard", "simple", "tendency"):
            with self.subTest(ai_route=ai_route):
                battle, actor, enemy = self.board()
                release = self.capture(battle, actor, enemy)
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == release.code)
                if ai_route == "standard":
                    choices = build_skill_candidates(battle, actor, action,
                                                      difficulty_profile("standard"), instant_only=False)
                    self.assertTrue(any(item.score > 0 for item in choices),
                                    "Stored skills must be valued by standard AI, not only be legal")
                    payload = max(choices, key=lambda item: item.score).payload
                elif ai_route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                battle.perform_action(payload)
                self.settle(battle)
                self.assertEqual(release.uses_this_turn, 1)

    def test_vacuum_and_release_player_preview_three_ai_routes(self):
        battle, actor, enemy = self.board()
        vacuum = actor.get_skill("xiaoyue_vacuum")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == vacuum.code)
        self.assertEqual(action["preview"]["selection"]["mode"], "pattern_cells")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(vacuum.can_use(battle, actor, payload)[0])
                battle.build_queued_action(payload)
        release = self.capture(battle, actor, enemy)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == release.code)
        self.assertEqual(action["preview"]["selection"]["mode"], "mimic_skill")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(release.can_use(battle, actor, payload)[0])
                battle.build_queued_action(payload)


if __name__ == "__main__":
    unittest.main()
