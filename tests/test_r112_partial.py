"""Source-confirmed R112 time field without guessing unresolved space rules."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.tenmon_r112 import TimeChaosField
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R112ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r112", ["excel_r031", "excel_r032"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r112")
        battle.add_unit(create_hero("elite_soldier", 1), Position(8, 8))
        allies = [unit for unit in battle.player_units(1) if unit is not actor]
        enemies = list(battle.player_units(2))
        return battle, actor, allies, enemies

    def test_exact_kit_is_hidden_and_no_space_rule_is_guessed(self):
        actor = create_hero("excel_r112", 1)
        self.assertEqual([skill.code for skill in actor.skills if skill.code.startswith("tenmon_")],
                         ["tenmon_space_fist", "tenmon_time_chaos", "tenmon_space_edge",
                          "tenmon_space_twist"])
        self.assertTrue(any(entry["code"] == "excel_r112" for entry in list_heroes()))

    def test_formal_cast_affects_both_teams_but_not_source_or_future_entry(self):
        battle, actor, allies, enemies = self.board()
        original = {unit.unit_id: unit.stat("speed") for unit in [actor, *allies, *enemies]}
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "tenmon_time_chaos"})
        self.assertTrue(any("时间混沌" in line for line in battle.logs))
        field = next(effect for effect in battle.field_effects if isinstance(effect, TimeChaosField))
        self.assertEqual(actor.stat("speed"), original[actor.unit_id])
        for unit in [*allies, *enemies]:
            self.assertEqual(unit.stat("speed"), max(1, original[unit.unit_id] - 3))
        later = create_hero("excel_r031", 2)
        landing = next(Position(x, y) for y in range(battle.height) for x in range(battle.width)
                       if battle.can_place_unit(later, Position(x, y)))
        battle.add_unit(later, landing)
        self.assertEqual(later.stat("speed"), max(1, later.base_stats.speed - 3))
        self.assertEqual(field.remaining_owner_turns, 4)

    def test_four_owner_ends_expire_field_and_restore_speed(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r112", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "tenmon_time_chaos"})
        field = next(effect for effect in battle.field_effects if isinstance(effect, TimeChaosField))
        slowed = enemy.stat("speed")
        for remaining in (3, 2, 1, 0):
            self.assertEqual(battle.active_turn_unit_id, actor.unit_id)
            battle.perform_action({"type": "end_turn"})
            if remaining:
                self.assertEqual(field.remaining_owner_turns, remaining)
                self.assertEqual(enemy.stat("speed"), slowed)
                battle.perform_action({"type": "end_turn"})
        self.assertNotIn(field, battle.field_effects)
        self.assertEqual(enemy.stat("speed"), enemy.base_stats.speed)

    def test_time_chaos_respects_magic_and_skill_effect_immunity(self):
        battle, actor, allies, enemies = self.board()
        immune = enemies[0]
        immune.magic_immunity = True
        before = immune.stat("speed")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "tenmon_time_chaos"})
        self.assertEqual(immune.stat("speed"), before)
        self.assertLess(enemies[1].stat("speed"), enemies[1].base_stats.speed)

    def test_player_and_three_ai_routes_use_same_self_action(self):
        battle, actor, allies, enemies = self.board()
        skill = actor.get_skill("tenmon_time_chaos")
        preview = skill.preview(battle, actor)
        self.assertFalse(preview["requires_target"])
        self.assertEqual(len(preview["cells"]), battle.width * battle.height)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["skill_code"], skill.code)

    @staticmethod
    def settle(battle):
        for _ in range(16):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("裂空拳连锁没有在16次跳过后结束")

    def test_space_fist_remote_area_cost_and_friendly_fire(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r112", "elite_soldier")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(4, 2)
        ally = create_hero("elite_soldier", 1)
        battle.add_unit(ally, Position(4, 3))
        enemy.max_health = enemy.current_hp = 12
        ally.max_health = ally.current_hp = 12
        skill = actor.get_skill("tenmon_space_fist")
        cells = next(pattern for pattern in skill.patterns(battle, actor)
                     if enemy.position in pattern and ally.position in pattern
                     and actor.position not in pattern)
        payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                   "cells": [cell.to_dict() for cell in cells]}
        self.assertTrue(skill.can_use(battle, actor, payload)[0])
        self.assertEqual(skill.preview(battle, actor)["selection"]["mode"], "pattern_cells")
        mana_before = actor.current_mana
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(actor.current_mana, mana_before - 1.5)
        self.assertLess(enemy.current_hp, 12)
        self.assertLess(ally.current_hp, 12)
        self.assertEqual(skill.uses_this_battle, 1)

    def test_space_fist_freezes_recipients_but_rechecks_departure(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r112", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(4, 2)
        enemy.max_health = enemy.current_hp = 12
        skill = actor.get_skill("tenmon_space_fist")
        cells = next(pattern for pattern in skill.patterns(battle, actor)
                     if enemy.position in pattern and actor.position not in pattern)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [cell.to_dict() for cell in cells]})
        self.assertIsNotNone(battle.pending_chain)
        battle.move_unit(enemy, Position(7, 7), via_skill=True, allow_anywhere=True)
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 12)

    def test_space_fist_has_ordinary_shield_and_magic_immunity_defenses(self):
        for defense in ("shield", "magic_immunity"):
            with self.subTest(defense=defense):
                with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
                    battle = create_battle("excel_r112", "elite_soldier")
                actor = next(iter(battle.player_units(1)))
                enemy = next(iter(battle.player_units(2)))
                actor.position, enemy.position = Position(2, 2), Position(4, 2)
                enemy.max_health = enemy.current_hp = 12
                if defense == "shield":
                    enemy.shields = 1
                else:
                    enemy.magic_immunity = True
                skill = actor.get_skill("tenmon_space_fist")
                cells = next(pattern for pattern in skill.patterns(battle, actor)
                             if enemy.position in pattern and actor.position not in pattern)
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": skill.code,
                                       "cells": [cell.to_dict() for cell in cells]})
                self.settle(battle)
                self.assertEqual(enemy.current_hp, 12)
                self.assertEqual(enemy.total_shields(), 0)
                self.assertEqual(actor.current_mana, 3.5)

    def test_space_fist_player_and_three_ai_share_legal_area(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r112", "elite_soldier")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(4, 2)
        skill = actor.get_skill("tenmon_space_fist")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
            self.assertIn(enemy.position, skill.chosen_cells(battle, actor, payload))
