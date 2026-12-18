"""R265 speed and damage rules retained after full completion."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R265ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r265", "elite_soldier")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(8, 3)
        actor.max_health = actor.current_hp = 10
        return battle, actor, enemy

    def test_exact_kit_and_public_gate(self):
        actor = create_hero("excel_r265", 1)
        self.assertIn("leopard_high_speed", actor.skill_map())
        self.assertIn("leopard_lotus", actor.skill_map())
        self.assertTrue(any(item.name == "豹头近远防御" for item in actor.traits))
        self.assertIn("beast_separation", actor.skill_map())
        self.assertTrue(any(entry["code"] == "excel_r265" for entry in list_heroes()))

    def test_speed_toggle_formal_stats_and_start_gate(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("leopard_high_speed")
        self.assertEqual((actor.stat("speed"), actor.stat("attack_range")), (4, 2))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.assertEqual((actor.stat("speed"), actor.stat("attack_range")), (7, 1))
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertTrue(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.assertEqual((actor.stat("speed"), actor.stat("attack_range")), (4, 2))

    def test_long_range_power_minus_one_leaves_explicit_hp_loss_alone(self):
        battle, actor, enemy = self.board()
        hit = battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=5,
                                                  defense_override=4, is_skill=True,
                                                  action_name="远程防御验证"))
        self.assertEqual((hit.attack_power, actor.current_hp), (4, 9.5))
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=0.25, is_skill=True,
                                            action_name="明确扣血"))
        self.assertEqual(actor.current_hp, 9.25)

    def test_near_damage_public_coin_and_probe_expectation(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(4, 3)
        with mock.patch.object(battle, "roll_chance", return_value=True) as roll:
            battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                                raw_damage=2, is_skill=True,
                                                action_name="近战防御验证"))
            roll.assert_called_once()
        self.assertEqual(actor.current_hp, 10)
        with mock.patch.object(battle, "roll_chance", return_value=False):
            battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                                raw_damage=2, is_skill=True,
                                                action_name="近战防御验证"))
        self.assertEqual(actor.current_hp, 8)
        actor.current_hp = 10
        battle._ai_probe_active = True
        try:
            with mock.patch.object(battle, "roll_chance", side_effect=AssertionError("probe rolled")):
                battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                                    raw_damage=2, is_skill=True,
                                                    action_name="预测防御验证"))
        finally:
            battle._ai_probe_active = False
        self.assertEqual(actor.current_hp, 9)

    def test_player_preview_and_three_ai_routes(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(10, 3)
        skill = actor.get_skill("leopard_high_speed")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertFalse(action["preview"]["requires_target"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["skill_code"], skill.code)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_lotus_without_destroyed_leopard_formally_changes_stats_once(self):
        battle, actor, enemy = self.board()
        lotus = actor.get_skill("leopard_lotus")
        self.assertTrue(lotus.can_use(battle, actor)[0])
        before = tuple(actor.stat(name) for name in ("attack", "defense", "speed"))
        self.assertEqual((3, 4, 4), before)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": lotus.code})
        self.assertEqual((4, 6, 1), tuple(actor.stat(name) for name in
                                             ("attack", "defense", "speed")))
        self.assertTrue(actor.has_status("王者的莲坐"))
        self.assertEqual(1, lotus.uses_this_battle)
        self.assertFalse(lotus.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        self.assertEqual((4, 6, 1), tuple(actor.stat(name) for name in
                                             ("attack", "defense", "speed")))

    def test_lotus_unplaceable_return_still_allows_stat_change(self):
        battle, actor, _ = self.board()
        dead = create_hero("excel_r061", 2)
        dead.alive = False
        battle.destroyed_units.append(dead)
        lotus = actor.get_skill("leopard_lotus")
        with mock.patch.object(lotus, "legal_landings", return_value=[]):
            self.assertTrue(lotus.can_use(battle, actor)[0])

    def test_lotus_player_preview_and_three_ai_routes(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(4, 3)
        actor.current_hp = 0.25
        skill = actor.get_skill("leopard_lotus")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertFalse(action["preview"]["requires_target"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(skill.code, payload["skill_code"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])


if __name__ == "__main__":
    unittest.main()
