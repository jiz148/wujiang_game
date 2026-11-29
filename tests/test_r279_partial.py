"""Focused R279 summon and attacker self-destruction rules."""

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


class R279ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r279"], ["elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(6, 3)
        enemy.max_health = enemy.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_public_exact_kit_and_source_stats(self):
        actor = create_hero("excel_r279", 1)
        self.assertEqual({"goblin_emperor_raid", "goblin_emperor_elite",
                          "goblin_emperor_tax", "goblin_emperor_custody",
                          "goblin_emperor_beg", "evasion"},
                         set(actor.skill_map()))
        self.assertTrue(any(item["code"] == "excel_r279" for item in list_heroes()))
        self.assertEqual((1, 2, 1, 1, 4),
                         tuple(actor.stat(stat) for stat in
                               ("attack", "defense", "speed", "attack_range", "mana")))

    def test_formal_double_summon_and_turn_limit(self):
        battle, actor, _ = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "goblin_emperor_raid",
                               "cells": [{"x": 4, "y": 3}, {"x": 4, "y": 4}]})
        self.settle(battle)
        raiders = [unit for unit in battle.player_units(1)
                   if unit.hero_code == "goblin_emperor_raider"]
        self.assertEqual(2, len(raiders))
        self.assertEqual({Position(4, 3), Position(4, 4)}, {unit.position for unit in raiders})
        self.assertEqual({actor.unit_id}, {unit.summoner_id for unit in raiders})
        self.assertFalse(actor.get_skill("goblin_emperor_raid").can_use(battle, actor)[0])

    def test_raider_attack_self_destroys_and_awards_only_own_emperor(self):
        battle, actor, enemy = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "goblin_emperor_raid",
                               "cells": [{"x": 4, "y": 3}, {"x": 4, "y": 4}]})
        self.settle(battle)
        raiders = [unit for unit in battle.player_units(1)
                   if unit.hero_code == "goblin_emperor_raider"]
        killed = next(unit for unit in raiders if unit.position == Position(4, 4))
        killed.current_hp, killed.alive = 0, False
        battle.remove_unit(killed)
        self.assertEqual(0, actor.mana_points)
        active = next(unit for unit in raiders if unit is not killed)
        active.turn_ready = active.can_act_on_entry_turn = True
        enemy.position = Position(5, 3)
        battle.perform_action({"type": "attack", "unit_id": active.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertNotIn(active.unit_id, battle.units)
        self.assertEqual(1, actor.mana_points)

    def test_elite_spends_points_and_has_exact_stats(self):
        battle, actor, _ = self.board()
        skill = actor.get_skill("goblin_emperor_elite")
        self.assertFalse(skill.can_use(battle, actor)[0])
        actor.gain_mana_points(2)
        self.assertTrue(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 4, "y": 3})
        self.settle(battle)
        elite = next(unit for unit in battle.player_units(1)
                     if unit.hero_code == "goblin_emperor_elite")
        self.assertEqual(0, actor.mana_points)
        self.assertEqual((4, 5, 4, 1), tuple(elite.stat(stat) for stat in
                         ("attack", "defense", "speed", "attack_range")))

    def test_preview_and_three_ai_routes_for_both_summons(self):
        battle, actor, _ = self.board()
        actor.gain_mana_points(2)
        for code in ("goblin_emperor_raid", "goblin_emperor_elite"):
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item.get("code") == code)
            self.assertTrue(action["preview"]["requires_target"])
            candidates = build_skill_candidates(battle, actor, action,
                                                difficulty_profile("standard"), instant_only=False)
            self.assertTrue(candidates)
            skill = actor.get_skill(code)
            for payload in (max(candidates, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload)
                self.assertEqual(code, payload["skill_code"])
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
            if code == "goblin_emperor_raid":
                self.assertEqual(2, len(max(candidates, key=lambda item: item.score).payload["cells"]))

    def test_custody_formal_skill_lock_and_three_turn_duration(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(5, 3)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "goblin_emperor_custody"})
        self.settle(battle)
        self.assertTrue(actor.has_status("收押"))
        self.assertTrue(enemy.has_status("哥布林收押监视"))
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "headshot"})
        self.settle(battle)
        locks = [status for status in enemy.statuses
                 if status.name == "哥布林收押封技"]
        self.assertEqual(1, len(locks))
        self.assertEqual("headshot", locks[0].skill_code)
        self.assertEqual(3, locks[0].duration)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertFalse(enemy.get_skill("headshot").can_use(battle, enemy)[0])

    def test_custody_start_only_and_no_simultaneous_tax(self):
        from wujiang.tactical.engine.core import StatusEffect
        battle, actor, enemy = self.board()
        actor.add_status(StatusEffect("通行税"))
        self.assertFalse(actor.get_skill("goblin_emperor_custody").can_use(battle, actor)[0])
        actor.remove_status(actor.get_status("通行税"), battle)
        actor.moved_this_turn = True
        self.assertFalse(actor.get_skill("goblin_emperor_custody").can_use(battle, actor)[0])

    def test_custody_preview_and_three_ai_routes(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(5, 3)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "goblin_emperor_custody")
        self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertTrue(candidates)
        for payload in (max(candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual("goblin_emperor_custody", payload["skill_code"])

    def test_three_ai_routes_formally_enable_custody(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                enemy.position = Position(5, 3)
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "goblin_emperor_custody")
                if route == "standard":
                    candidates = build_skill_candidates(
                        battle, actor, action, difficulty_profile("standard"),
                        instant_only=False)
                    self.assertTrue(candidates)
                    payload = max(candidates, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                battle.perform_action(payload)
                self.settle(battle)
                self.assertTrue(actor.has_status("收押"))
                self.assertTrue(enemy.has_status("哥布林收押监视"))

    def test_custody_uses_any_allied_goblin_as_aura_center(self):
        from wujiang.tactical.heroes.goblin_emperor_r279 import GoblinElite
        battle, actor, enemy = self.board()
        battle.summon_unit(GoblinElite(1), Position(4, 3), summoner=actor)
        self.assertEqual(3, battle.distance_between_units(actor, enemy))
        preview = actor.get_skill("goblin_emperor_custody").preview(battle, actor)
        self.assertIn(enemy.unit_id, preview["target_unit_ids"])

    def test_custody_snapshots_declared_coverage_before_skill_moves(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(5, 3)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "goblin_emperor_custody"})
        self.settle(battle)
        watcher = enemy.get_status("哥布林收押监视")
        skill = enemy.get_skill("shensu")
        watcher.on_any_skill_declared(battle, enemy, skill)
        enemy.position = Position(9, 9)
        watcher.on_own_skill_finished(battle, enemy, skill)
        self.assertTrue(any(status.name == "哥布林收押封技"
                            and status.skill_code == "shensu" for status in enemy.statuses))


if __name__ == "__main__":
    unittest.main()
