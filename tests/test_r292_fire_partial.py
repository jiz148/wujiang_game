"""R292 天火 hostile branch; ally healing remains unanswered and hidden."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.mechanics.frost_weather import FrostWeatherEffect
from wujiang.tactical.heroes.registry import create_battle, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R292HeavenFire(unittest.TestCase):
    @staticmethod
    def board(*, ally=False):
        team = ["excel_r292", "elite_soldier"] if ally else ["excel_r292"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(team, ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r292")
        friend = next((unit for unit in battle.player_units(1) if unit is not actor), None)
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(1, 2), Position(3, 2)
        if friend is not None:
            friend.position = Position(3, 3)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id]
                                    + ([friend.unit_id] if friend else []))
        battle.start_current_turn()
        enemy.max_health = enemy.current_hp = 10
        enemy.base_stats.defense = 4
        return battle, actor, enemy, friend

    @staticmethod
    def settle(battle):
        for _ in range(12):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("天火连锁未结束")

    def test_paid_and_free_formal_damage(self):
        outcomes = {}
        for mode in ("paid", "free"):
            battle, actor, enemy, _ = self.board()
            skill = actor.get_skill("hysterical_heaven_fire")
            cells = next(pattern for pattern in skill.patterns(battle, actor)
                         if enemy.position in pattern)
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": skill.code, "choice_code": mode,
                       "cells": [cell.to_dict() for cell in cells]}
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
            before_mana = actor.current_mana
            battle.perform_action(payload)
            self.assertIsNotNone(battle.pending_chain)
            self.settle(battle)
            outcomes[mode] = (before_mana - actor.current_mana,
                              10 - enemy.current_hp, skill.uses_this_turn)
        self.assertEqual((0.5, 0.5, 1), outcomes["paid"])
        self.assertEqual((0, 0.25, 1), outcomes["free"])
        self.assertTrue(any(item["code"] == "excel_r292" for item in list_heroes()))

    def test_ally_overlapping_area_heals_without_friendly_damage(self):
        battle, actor, enemy, friend = self.board(ally=True)
        skill = actor.get_skill("hysterical_heaven_fire")
        cells = [Position(3, 2), Position(3, 3), Position(4, 2), Position(4, 3)]
        payload = {"choice_code": "free", "cells": [cell.to_dict() for cell in cells]}
        self.assertTrue(skill.can_use(battle, actor, payload)[0])
        self.assertTrue(any(set(cells) == set(pattern) for pattern in skill.patterns(battle, actor)))
        friend.current_hp = friend.max_health / 2
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, **payload})
        self.settle(battle)
        self.assertEqual(friend.max_health * 0.75, friend.current_hp)
        self.assertLess(enemy.current_hp, 10)

    def test_frost_weather_changes_both_mode_costs(self):
        battle, actor, _, _ = self.board()
        battle.add_field_effect(FrostWeatherEffect(), source=actor)
        skill = actor.get_skill("hysterical_heaven_fire")
        self.assertEqual(1.5, skill.mana_cost_for_payload(
            battle, actor, {"choice_code": "paid"}))
        self.assertEqual(1, skill.mana_cost_for_payload(
            battle, actor, {"choice_code": "free"}))
        labels = [choice["label"] for choice in skill.preview(battle, actor)["selection"]["choices"]]
        self.assertIn("费1.5魔", labels[0])
        self.assertIn("现费1魔", labels[1])

    def test_player_preview_and_three_ai_pick_legal_free_cast(self):
        battle, actor, enemy, _ = self.board()
        actor.current_mana = 0
        skill = actor.get_skill("hysterical_heaven_fire")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertEqual("choice_pattern", action["preview"]["selection"]["mode"])
        self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["choice_code"], "free")
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_god_wind_three_square_paid_free_and_ally_boundary(self):
        outcomes = {}
        for mode in ("paid", "free"):
            battle, actor, enemy, _ = self.board()
            skill = actor.get_skill("hysterical_god_wind")
            cells = next(pattern for pattern in skill.patterns(battle, actor)
                         if enemy.position in pattern)
            self.assertEqual(len(cells), 9)
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": skill.code, "choice_code": mode,
                       "cells": [cell.to_dict() for cell in cells]}
            before_mana = actor.current_mana
            battle.perform_action(payload)
            self.assertIsNotNone(battle.pending_chain)
            self.settle(battle)
            outcomes[mode] = (before_mana - actor.current_mana, 10 - enemy.current_hp)
        self.assertEqual((0.5, 0.5), outcomes["paid"])
        self.assertEqual((0, 0.25), outcomes["free"])
        battle, actor, _, friend = self.board(ally=True)
        skill = actor.get_skill("hysterical_god_wind")
        self.assertTrue(any(friend.position in pattern
                            for pattern in skill.patterns(battle, actor)))

    def test_god_wind_three_ai_routes_free_cast(self):
        battle, actor, enemy, _ = self.board()
        actor.current_mana = 0
        skill = actor.get_skill("hysterical_god_wind")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertEqual("choice_pattern", action["preview"]["selection"]["mode"])
        self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["choice_code"], "free")
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_area_targets_each_declared_enemy_and_rechecks_live_position(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r292"], ["elite_soldier", "elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        enemies = list(battle.player_units(2))
        actor.position = Position(1, 2)
        enemies[0].position, enemies[1].position = Position(3, 1), Position(3, 2)
        battle.configure_turn_order([actor.unit_id, *[unit.unit_id for unit in enemies]])
        battle.start_current_turn()
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 10
            enemy.base_stats.defense = 4
        skill = actor.get_skill("hysterical_god_wind")
        cells = next(pattern for pattern in skill.patterns(battle, actor)
                     if all(enemy.position in pattern for enemy in enemies))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "choice_code": "paid",
                               "cells": [cell.to_dict() for cell in cells]})
        self.assertIsNotNone(battle.pending_chain)
        enemies[1].position = Position(10, 10)
        self.settle(battle)
        self.assertEqual(9.5, enemies[0].current_hp)
        self.assertEqual(10, enemies[1].current_hp)

    def test_ai_does_not_fire_either_area_at_empty_space(self):
        battle, actor, enemy, _ = self.board()
        enemy.position = Position(10, 10)
        for code in ("hysterical_god_wind", "hysterical_heaven_fire"):
            skill = actor.get_skill(code)
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item.get("code") == code)
            self.assertEqual([], skill.ai_payload_candidates(battle, actor, action))
            self.assertEqual("no_effective_visible_target_in_area",
                             skill.ai_empty_payload_filter_reason(
                                 SimpleNamespace(battle=battle, actor=actor, action=action), []))
            self.assertIsNone(simple_skill(battle, actor, action))
            self.assertIsNone(tendency_skill(battle, actor, action))


if __name__ == "__main__":
    unittest.main()
