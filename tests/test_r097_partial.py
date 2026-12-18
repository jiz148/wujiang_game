"""R097 source-confirmed sword form, armor and X skills; hero remains hidden."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.hero_king_r097 import HeroKingXSlashStatus
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_attack_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _attack_payload as simple_attack
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _attack as tendency_attack
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R097ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r097", "elite_soldier")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        enemy.max_health = enemy.current_hp = 10
        return battle, actor, enemy

    @staticmethod
    def skill_action(battle, actor, code):
        return next(action for action in battle.action_snapshot_for(actor)["actions"]
                    if action.get("code") == code)

    @staticmethod
    def settle(battle):
        for _ in range(12):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R097 连锁未在12次选择内完成")

    def test_exact_kit_is_public(self):
        actor = create_hero("excel_r097", 1)
        self.assertEqual([skill.code for skill in actor.skills if skill.code.startswith("hero_king_")],
                         ["hero_king_treasure", "hero_king_throne", "hero_king_ea",
                          "hero_king_sword_chant", "hero_king_aria_armor",
                          "hero_king_x_dash", "hero_king_x_slash"])
        self.assertTrue(any(entry["code"] == "excel_r097" for entry in list_heroes()))
        battle, live_actor, enemy = self.board()
        self.assertFalse(live_actor.get_skill("hero_king_aria_armor").can_use(
            battle, live_actor)[0])

    def test_chant_changes_role_range_and_formal_attacks_gain_resources(self):
        battle, actor, enemy = self.board()
        actor.max_health = 10
        actor.current_hp = 9
        self.assertEqual(actor.stat("attack_range"), 5)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        self.assertEqual(actor.role, "剑士")
        self.assertEqual(actor.stat("attack_range"), 1)
        self.assertIn("hero_king_sword_chant", actor.skill_map())
        self.assertEqual(actor.mana_points, 0)
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertLess(enemy.current_hp, 10)
        self.assertEqual(actor.current_hp, 9.25)
        self.assertEqual(actor.mana_points, 1)

    def test_armor_spends_point_reduces_power_before_defense_and_expires(self):
        battle, actor, enemy = self.board()
        actor.max_health = actor.current_hp = 10
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        actor.gain_mana_points(1)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_aria_armor"})
        self.assertEqual(actor.mana_points, 0)
        self.assertTrue(actor.has_status("咏叹之铠"))
        self.assertFalse(actor.get_skill("hero_king_aria_armor").can_use(battle, actor)[0])
        hit = battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                                  attack_power=7, defense_override=4,
                                                  is_skill=True, action_name="铠减伤验证"))
        self.assertEqual((hit.attack_power, actor.current_hp), (4, 9.5))
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            attack_power=2, is_skill=False,
                                            action_name="铠减伤下限"))
        self.assertEqual(actor.current_hp, 9.5)
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            attack_power=0, raw_damage=0.25,
                                            is_skill=True, action_name="明确扣血"))
        self.assertEqual(actor.current_hp, 9.25)
        battle.perform_action({"type": "end_turn"})
        self.assertTrue(actor.has_status("咏叹之铠"))
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(actor.has_status("咏叹之铠"))

    def test_chant_rewards_a_formal_attack_even_when_shield_blocks_damage(self):
        battle, actor, enemy = self.board()
        actor.max_health = 10
        actor.current_hp = 9
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        enemy.shields = 1
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 10)
        self.assertEqual(actor.current_hp, 9.25)
        self.assertEqual(actor.mana_points, 1)

    def test_player_and_three_ai_routes_cover_chant_and_armor(self):
        battle, actor, enemy = self.board()
        chant = actor.get_skill("hero_king_sword_chant")
        self.assertFalse(chant.preview(battle, actor)["requires_target"])
        for code in ("hero_king_sword_chant", "hero_king_aria_armor"):
            if code == "hero_king_aria_armor":
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": "hero_king_sword_chant"})
                actor.gain_mana_points(1)
            action = self.skill_action(battle, actor, code)
            standard = build_skill_candidates(battle, actor, action,
                                              difficulty_profile("standard"), instant_only=False)
            self.assertTrue(standard)
            for payload in (max(standard, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload)
                self.assertEqual(payload["skill_code"], code)

    def test_x_dash_requires_sword_and_point_then_moves_without_hitting_anchor(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(8, 8)
        skill = actor.get_skill("hero_king_x_dash")
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        actor.gain_mana_points(1)
        preview = skill.preview(battle, actor)
        self.assertEqual(preview["selection"]["mode"], "unit_then_destination")
        landing = preview["destinations_by_target"][enemy.unit_id][0]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_x_dash",
                               "target_unit_id": enemy.unit_id,
                               "dest_x": landing["x"], "dest_y": landing["y"]})
        self.assertEqual(actor.position, Position(**landing))
        self.assertEqual(actor.mana_points, 0)
        self.assertEqual(enemy.current_hp, 10)
        self.assertIsNone(battle.pending_chain)

    def test_x_dash_player_and_three_ai_landings_are_legal(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(8, 8)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        actor.gain_mana_points(1)
        skill = actor.get_skill("hero_king_x_dash")
        action = self.skill_action(battle, actor, skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["target_unit_id"], enemy.unit_id)
            self.assertIn(Position(payload["dest_x"], payload["dest_y"]),
                          skill.choices(battle, actor)[enemy.unit_id])

    def test_x_slash_arc_shape_two_attacks_and_three_ai_routes(self):
        battle, actor, enemy = self.board()
        second = create_hero("elite_soldier", 2)
        second.max_health = second.current_hp = 10
        battle.add_unit(second, Position(4, 4))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_x_slash"})
        self.assertEqual(actor.attack_actions_per_turn(), 2)
        snapshot = battle.action_snapshot_for(actor)
        attack_action = next(item for item in snapshot["actions"] if item.get("code") == "attack")
        self.assertEqual(attack_action["preview"]["selection"]["mode"], "choice_pattern")
        standard = build_attack_candidates(battle, actor, attack_action,
                                           difficulty_profile("standard"))
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_attack(battle, actor, snapshot),
                        tendency_attack(battle, actor, snapshot)):
            self.assertIsNotNone(payload)
            self.assertIn(payload.get("choice_code"),
                          {choice["code"] for choice in attack_action["preview"]["selection"]["choices"]})
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id, "choice_code": "right"})
        self.settle(battle)
        self.assertEqual(actor.attacks_used, 1)
        self.assertLess(enemy.current_hp, 10)
        self.assertLess(second.current_hp, 10)

    def test_enemy_skill_chain_pierces_only_following_attack(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r097", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        enemy.max_health = enemy.current_hp = 10
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_sword_chant"})
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hero_king_x_slash"})
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id, "choice_code": "right"})
        self.assertIsNotNone(battle.pending_chain)
        battle.perform_action({"type": "chain_react", "unit_id": enemy.unit_id,
                               "action_code": "natsume_wind_wall",
                               "target_unit_ids": [enemy.unit_id]})
        self.settle(battle)
        status = actor.get_status("X斩击")
        self.assertIsInstance(status, HeroKingXSlashStatus)
        self.assertEqual(status.piercing_charges, 1)
        self.assertEqual(enemy.current_hp, 10)
        enemy.shields = 1
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id, "choice_code": "right"})
        self.settle(battle)
        self.assertEqual(status.piercing_charges, 0)
        self.assertLess(enemy.current_hp, 10)
