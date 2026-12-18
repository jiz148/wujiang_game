"""R297 fixed 2×2 body and end-of-owner-turn piercing drain."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, StatusEffect
from wujiang.tactical.heroes.common import MagicImmunityStatus
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R297ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r297", "elite_soldier"],
                                   ["elite_soldier", "elite_soldier"])
        king = next(unit for unit in battle.player_units(1)
                    if unit.hero_code == "excel_r297")
        ally = next(unit for unit in battle.player_units(1) if unit is not king)
        enemies = list(battle.player_units(2))
        king.position = Position(2, 2)
        ally.position = Position(4, 4)
        enemies[0].position = Position(7, 2)
        enemies[1].position = Position(12, 12)
        king.current_mana = 0
        for target in enemies:
            target.current_mana = 2
        battle.configure_turn_order([king.unit_id, ally.unit_id]
                                    + [unit.unit_id for unit in enemies])
        battle.start_current_turn()
        return battle, king, ally, enemies

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R297 focused chain failed to settle")

    def test_hidden_fixed_body_and_exact_trait(self):
        king = create_hero("excel_r297", 1)
        self.assertEqual((king.footprint_width, king.footprint_height), (2, 2))
        self.assertEqual(set(king.skill_map()), {"shensu", "pierce", "protection", "sand_king_gust",
                                                 "sand_king_inducement", "sand_king_void_flow",
                                                 "sand_king_same_travel"})
        self.assertTrue(any(trait.name == "沙王周围吸魔" for trait in king.traits))
        self.assertTrue(any(row["code"] == "excel_r297" for row in list_heroes()))

    def test_only_own_turn_end_drains_nearby_enemy_hero(self):
        battle, king, ally, enemies = self.board()
        near, far = enemies
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertEqual(near.current_mana, 1)
        self.assertEqual(far.current_mana, 2)
        self.assertEqual(king.current_mana, 1)
        self.assertTrue(any("等待玩家 2 的连锁响应" in line for line in battle.logs))
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertEqual(near.current_mana, 1)
        self.assertEqual(king.current_mana, 1)

    def test_piercing_drain_consumes_shield_but_magic_immunity_stops_it(self):
        battle, king, ally, enemies = self.board()
        near = enemies[0]
        near.shields = 2
        aura = next(trait for trait in king.traits if trait.name == "沙王周围吸魔")
        aura.on_any_turn_end(battle, king.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual(near.shields, 1)
        self.assertEqual(near.current_mana, 1)
        battle, king, ally, enemies = self.board()
        near = enemies[0]
        near.shields = 2
        near.add_status(MagicImmunityStatus(), source=near)
        aura = next(trait for trait in king.traits if trait.name == "沙王周围吸魔")
        aura.on_any_turn_end(battle, king.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual(near.shields, 2)
        self.assertEqual(near.current_mana, 2)

    def test_target_moving_out_before_followup_gets_no_drain(self):
        battle, king, ally, enemies = self.board()
        near = enemies[0]
        battle.perform_action({"type": "end_turn"})
        self.assertIsNotNone(battle.pending_chain)
        near.position = Position(12, 10)
        self.settle(battle)
        self.assertEqual(near.current_mana, 2)

    def test_same_owner_same_turn_does_not_double_drain_or_break_shield(self):
        battle, king, ally, enemies = self.board()
        near = enemies[0]
        near.shields = 2
        aura = next(trait for trait in king.traits if trait.name == "沙王周围吸魔")
        aura.on_any_turn_end(battle, king.player_id)
        aura.on_any_turn_end(battle, king.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual((near.current_mana, near.shields, king.current_mana), (1, 1, 1))

    def test_dodge_and_mana_drain_immunity_keep_mana(self):
        battle, king, ally, enemies = self.board()
        near = enemies[0]
        near.dodge_charges = 1
        aura = next(trait for trait in king.traits if trait.name == "沙王周围吸魔")
        aura.on_any_turn_end(battle, king.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual((near.current_mana, near.dodge_charges), (2, 0))

        class DrainImmunity(StatusEffect):
            prevents_mana_drain = True

            def __init__(self):
                super().__init__("免吸魔测试", "")

        battle, king, ally, enemies = self.board()
        near = enemies[0]
        near.add_status(DrainImmunity(), source=near)
        aura = next(trait for trait in king.traits if trait.name == "沙王周围吸魔")
        aura.on_any_turn_end(battle, king.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual(near.current_mana, 2)

    def test_summon_is_not_a_target_of_hero_only_aura(self):
        battle, king, ally, enemies = self.board()
        near = enemies[0]
        near.is_summon = True
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertEqual(near.current_mana, 2)

    def test_gust_piercing_end_hits_both_sides_and_local_weather_follows_body(self):
        battle, king, ally, enemies = self.board()
        enemy = enemies[0]
        enemy.position = Position(4, 2)
        king.current_mana = 5
        enemy.max_health = enemy.current_hp = 20
        ally.max_health = ally.current_hp = 20
        skill = king.get_skill("sand_king_gust")
        self.assertTrue(skill.can_use(battle, king)[0])
        preview = skill.preview(battle, king)
        self.assertIn(enemy.unit_id, preview["target_unit_ids"])
        battle.perform_action({"type": "skill", "unit_id": king.unit_id,
                               "skill_code": skill.code})
        self.settle(battle)
        self.assertEqual(king.current_mana, 4.5)
        self.assertTrue(battle.unit_in_weather("沙尘", king))
        self.assertTrue(battle.unit_in_weather("沙尘", enemy))
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        for unit in (ally, enemy):
            self.assertEqual(unit.current_hp, 20 - battle.damage_rule.calculate_damage(3, unit.stat("defense")))
        self.assertTrue(any("等待玩家 2 的连锁响应" in line for line in battle.logs))
        king.position = Position(8, 8)
        self.assertFalse(battle.unit_in_weather("沙尘", enemy))
        self.assertTrue(battle.unit_in_weather("沙尘", king))

    def test_gust_three_owner_turn_ends_then_weather_expires(self):
        battle, king, ally, enemies = self.board()
        king.current_mana = 5
        battle.perform_action({"type": "skill", "unit_id": king.unit_id,
                               "skill_code": "sand_king_gust"})
        self.settle(battle)
        status = king.get_status("巨蝎的突风")
        self.assertIsNotNone(status)
        self.assertEqual(status.duration, 3)
        for left in (2, 1, 0):
            status.on_owner_turn_end(battle)
            battle.advance_followup_actions()
            self.settle(battle)
            self.assertEqual(status.duration, left)
        self.assertFalse(king.has_status("巨蝎的突风"))
        self.assertFalse(battle.unit_in_weather("沙尘", king))

    def test_gust_player_preview_and_three_ai_routes(self):
        battle, king, ally, enemies = self.board()
        king.current_mana = 5
        ally.position = Position(10, 10)
        enemies[0].position = Position(4, 2)
        skill = king.get_skill("sand_king_gust")
        preview = skill.preview(battle, king)
        self.assertIn(enemies[0].unit_id, preview["target_unit_ids"])
        action = next(row for row in battle.action_snapshot_for(king)["actions"]
                      if row.get("code") == skill.code)
        standard = build_skill_candidates(battle, king, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, king, action),
                        tendency_skill(battle, king, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, king, payload)[0])

    def test_local_weather_damages_non_earth_on_own_turn_end(self):
        battle, king, ally, enemies = self.board()
        king.current_mana = 5
        ally.attribute = "风"
        ally.max_health = ally.current_hp = 20
        battle.perform_action({"type": "skill", "unit_id": king.unit_id,
                               "skill_code": "sand_king_gust"})
        self.settle(battle)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        before = ally.current_hp
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertEqual(round(before - ally.current_hp, 4), 0.0625)

    def test_global_sandstorm_keeps_separate_local_field(self):
        from wujiang.tactical.heroes.mechanics.sandstorm import SandstormWeatherEffect
        from wujiang.tactical.heroes.sand_king_r297 import SandKingGustWeather

        battle, king, ally, enemies = self.board()
        king.current_mana = 5
        battle.perform_action({"type": "skill", "unit_id": king.unit_id,
                               "skill_code": "sand_king_gust"})
        self.settle(battle)
        battle.add_field_effect(SandstormWeatherEffect(duration=2))
        self.assertTrue(any(isinstance(effect, SandKingGustWeather)
                            for effect in battle.field_effects))
        self.assertTrue(any(isinstance(effect, SandstormWeatherEffect)
                            for effect in battle.field_effects))


if __name__ == "__main__":
    unittest.main()
