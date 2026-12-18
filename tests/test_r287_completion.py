"""R287 answered fist ordering and flaming flyover through formal actions."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.flame_hero_r287 import FlameFlyingFist, _owned_fist
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R287CompletionTests(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r287", "elite_soldier"], ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r287")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(4, 3), Position(5, 3)
        for unit in (actor, ally, enemy):
            unit.max_health = unit.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        for _ in range(25):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R287 连锁未结算")

    def test_fist_first_cast_summons_and_second_only_destroys(self):
        battle, actor, ally, enemy = self.board()
        skill = actor.get_skill("flame_flying_fist")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertIn({"x": 7, "y": 3}, action["preview"]["cells"])
        self.assertTrue(build_skill_candidates(battle, actor, action,
                                                difficulty_profile("standard"), instant_only=False))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 7, "y": 3})
        self.settle(battle)
        fist = _owned_fist(battle, actor)
        self.assertIsInstance(fist, FlameFlyingFist)
        self.assertEqual(fist.position, Position(7, 3))
        self.assertEqual((fist.stat("attack"), fist.stat("defense"),
                          fist.stat("speed"), fist.stat("attack_range")), (3, 999, 0, 1))
        power = actor.position.distance_to(fist.position)
        for unit in (ally, enemy):
            self.assertEqual(unit.current_hp, 20 - battle.damage_rule.calculate_damage(power, unit.stat("defense")))
        first_hp = enemy.current_hp
        ally.position = Position(9, 9)
        preview = skill.preview(battle, actor)
        self.assertEqual(preview["cells"], [{"x": 7, "y": 3}])
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        for payload in (simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
            self.assertEqual((payload["x"], payload["y"]), (7, 3))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 7, "y": 3})
        self.settle(battle)
        self.assertIsNone(_owned_fist(battle, actor))
        self.assertEqual(enemy.current_hp, first_hp - battle.damage_rule.calculate_damage(power, enemy.stat("defense")))

    def test_fire_flyover_hits_path_once_and_resets_ultimate(self):
        battle, actor, ally, enemy = self.board()
        ally.position, enemy.position = Position(5, 3), Position(4, 3)
        skill = actor.get_skill("flame_flyover")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertIn({"x": 6, "y": 3}, action["preview"]["cells"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 6, "y": 3})
        self.settle(battle)
        self.assertEqual(actor.position, Position(6, 3))
        self.assertLess(enemy.current_hp, 20)
        self.assertLess(ally.current_hp, 20)
        self.assertIn(enemy.unit_id, skill.hit_this_owner_turn)
        self.assertIn(ally.unit_id, skill.hit_this_owner_turn)
        self.assertEqual(skill.uses_this_turn, 0)
        enemy_hp = enemy.current_hp
        actor.position = Position(3, 3)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 6, "y": 3})
        self.settle(battle)
        self.assertEqual(enemy.current_hp, enemy_hp)

    def test_fire_flyover_respects_transformed_current_attack(self):
        battle, actor, ally, enemy = self.board()
        ally.position, enemy.position = Position(9, 9), Position(4, 3)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "flame_hero_form"})
        self.assertEqual(actor.stat("attack"), 1)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "flame_flyover", "x": 6, "y": 3})
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 19.75)

    def test_three_ai_routes_formally_cast_fist_on_open_line(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, ally, enemy = self.board()
                ally.position = Position(9, 9)
                skill = actor.get_skill("flame_flying_fist")
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == skill.code)
                if route == "standard":
                    candidates = build_skill_candidates(battle, actor, action,
                                                          difficulty_profile("standard"), instant_only=False)
                    payload = max(candidates, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
                battle.perform_action(payload)
                self.settle(battle)
                self.assertIsNotNone(_owned_fist(battle, actor))
                self.assertTrue(any("召唤飞拳" in line for line in battle.logs))

    def test_three_ai_routes_formally_cast_flame_flyover_on_open_line(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, ally, enemy = self.board()
                ally.position, enemy.position = Position(9, 9), Position(4, 3)
                skill = actor.get_skill("flame_flyover")
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == skill.code)
                if route == "standard":
                    candidates = build_skill_candidates(battle, actor, action,
                                                          difficulty_profile("standard"), instant_only=False)
                    payload = max(candidates, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
                battle.perform_action(payload)
                self.settle(battle)
                self.assertTrue(any("火焰飞越" in line for line in battle.logs))


if __name__ == "__main__":
    unittest.main()
