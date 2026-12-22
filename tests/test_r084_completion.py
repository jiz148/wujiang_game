"""R084 final source answers: path, delayed move, copy and six-sided parade."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.heroes.yokai_completion import (
    YokaiGhost, YokaiMovePending, YokaiReplica, YokaiTransformStatus,
)
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R084Completion(unittest.TestCase):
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
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R084 连锁未结束")

    def test_exact_skills_and_compact_player_path_selection(self):
        actor = create_hero("excel_r084", 1)
        self.assertEqual([skill.code for skill in actor.skills], [
            "evasion", "shensu", "yokai_large_drain", "yokai_move",
            "yokai_transform", "yokai_stab", "yokai_intimidate",
            "yokai_passive_seal", "yokai_night_parade",
        ])
        battle, actor, enemy = self.board()
        preview = actor.get_skill("yokai_stab").preview(battle, actor)
        self.assertEqual(preview["selection"]["mode"], "skill_path")
        self.assertEqual(preview["selection"]["max_steps"], 7)
        self.assertNotIn("patterns", preview["selection"])
        self.assertIn(enemy.unit_id, preview["target_unit_ids"])

    def test_stab_seven_cells_hit_each_declared_unit_once_without_moving(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("yokai_stab")
        path = [cell.to_dict() for cell in (
            Position(4, 3), Position(5, 3), Position(6, 3), Position(7, 3),
            Position(7, 4), Position(6, 4), Position(5, 4))]
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": skill.code, "cells": path}
        self.assertTrue(skill.can_use(battle, actor, payload)[0])
        self.assertFalse(skill.can_use(battle, actor, {**payload, "cells": path[:6]})[0])
        self.assertFalse(skill.can_use(battle, actor, {**payload, "cells": [*path[:2], path[0], *path[3:]]})[0])
        before = enemy.current_hp
        battle.perform_action(payload)
        self.settle(battle)
        self.assertLess(enemy.current_hp, before)
        self.assertEqual(actor.position, Position(3, 3))

    def test_delayed_move_uses_third_future_owner_turn_and_choice(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("yokai_move")
        self.assertIn(enemy.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        skill.execute(battle, actor, {"target_unit_id": enemy.unit_id})
        pending = actor.get_status("秘术。移预告")
        self.assertIsInstance(pending, YokaiMovePending)
        pending.on_owner_turn_start(battle)
        pending.on_owner_turn_start(battle)
        self.assertEqual(actor.position, Position(3, 3))
        landing = next(cell for cell in pending.landings(battle) if cell != actor.position)
        with mock.patch.object(battle, "optional_position_choice", return_value=f"{landing.x},{landing.y}"):
            pending.on_owner_turn_start(battle)
        self.assertEqual(actor.position, landing)
        self.assertFalse(actor.has_status("秘术。移预告"))

    def test_transform_copy_shares_mana_and_skill_ledgers(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("yokai_transform")
        cell = skill.landings(battle, actor)[0]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": cell.x, "y": cell.y})
        self.settle(battle)
        copies = [unit for unit in battle.player_units(1) if isinstance(unit, YokaiReplica)]
        self.assertEqual(len(copies), 1)
        replica = copies[0]
        self.assertEqual(replica.position, cell)
        self.assertFalse(replica.is_clone or replica.cannot_attack or replica.cannot_use_skills)
        self.assertIsNone(next((item for item in replica.skills if item.code == "yokai_transform"), None))
        self.assertEqual(replica.current_mana, actor.current_mana)
        self.assertIsInstance(actor.get_status("秘术。化"), YokaiTransformStatus)
        self.assertEqual(actor.stat("attack"), actor.base_stats.attack + 1)
        replica.current_mana -= 1
        self.assertEqual(replica.current_mana, actor.current_mana)
        root_skill = actor.get_skill("yokai_intimidate")
        copy_skill = replica.get_skill("yokai_intimidate")
        copy_skill.prepay_resources(battle, replica, {"target_unit_id": enemy.unit_id})
        self.assertEqual(root_skill.uses_this_turn, copy_skill.uses_this_turn)
        self.assertEqual(root_skill.uses_this_battle, copy_skill.uses_this_battle)
        self.assertEqual(root_skill.uses_this_turn, 1)

    def test_recast_removes_old_copy_and_can_reuse_its_cell(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("yokai_transform")
        cell = skill.landings(battle, actor)[0]
        action = {"type": "skill", "unit_id": actor.unit_id,
                  "skill_code": skill.code, "x": cell.x, "y": cell.y}
        battle.perform_action(action)
        self.settle(battle)
        old = next(unit for unit in battle.player_units(1) if isinstance(unit, YokaiReplica))
        skill.uses_this_battle = 0  # Enemy-hero kill reset permits the second cast.
        self.assertTrue(skill.can_use(battle, actor, action)[0])
        battle.perform_action(action)
        self.settle(battle)
        copies = [unit for unit in battle.player_units(1) if isinstance(unit, YokaiReplica)]
        self.assertEqual(len(copies), 1)
        self.assertNotEqual(copies[0].unit_id, old.unit_id)
        self.assertEqual(copies[0].position, cell)
        self.assertEqual(actor.stat("attack"), actor.base_stats.attack + 1)

    def test_parade_public_roll_and_dynamic_zero_mana_ghosts(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("yokai_night_parade")
        with mock.patch.object(battle, "roll_die", return_value=3), mock.patch.object(
                battle, "optional_position_choice",
                side_effect=lambda unit, choices, **kwargs: choices[0]):
            skill.execute(battle, actor, {})
        ghosts = [unit for unit in battle.player_units(1) if isinstance(unit, YokaiGhost)]
        self.assertEqual(len(ghosts), 3)
        self.assertTrue(all(unit.turn_ready and unit.current_mana == 0 for unit in ghosts))
        actor.base_stats.attack += 1
        self.assertTrue(all(unit.stat("attack") == actor.stat("attack") for unit in ghosts))
        self.assertTrue(any("3 点" in line for line in battle.logs))

    def test_three_ai_routes_supply_valid_complete_payloads(self):
        battle, actor, enemy = self.board()
        for code in ("yokai_stab", "yokai_move", "yokai_transform", "yokai_night_parade"):
            skill = actor.get_skill(code)
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item.get("code") == code)
            standard = build_skill_candidates(battle, actor, action,
                                              difficulty_profile("standard"), instant_only=False)
            self.assertTrue(standard, code)
            for payload in (max(standard, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload, code)
                self.assertTrue(skill.can_use(battle, actor, payload)[0], (code, payload))


if __name__ == "__main__":
    unittest.main()
