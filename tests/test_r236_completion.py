"""R236 attack, mount, area and damage-triggered ultimate reset behavior."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.giant_knight_completion import GiantRockHorse
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.heroes.sacred_magus_king import MagusIceWall
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R236AnsweredRules(unittest.TestCase):
    @staticmethod
    def board(enemy_code="elite_soldier"):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r236", enemy_code)
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(7, 3)
        battle.mounted_unit_for(actor).position = actor.position
        enemy.max_health = enemy.current_hp = 30
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("连锁未在20次跳过内结束")

    def test_four_cell_basic_attack_uses_range_start_and_actual_area(self):
        battle, actor, enemy = self.board()
        trait = next(trait for trait in actor.traits if trait.name == "四格攻击")
        area = next(cells for cells in trait.basic_attack_preview(battle, actor)["selection"]["patterns"]
                    if {"x": 7, "y": 3} in cells and {"x": 6, "y": 3} in cells)
        self.assertEqual(len(area), 3)  # Board edge clips the nominal four-cell line.
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id, "cells": area})
        self.settle(battle)
        self.assertLess(enemy.current_hp, 30)
        self.assertEqual(actor.attacks_used, 1)

    def test_horse_summon_is_nearby_mobile_one_hp_and_cooldown(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("giant_rock_horse")
        horse = battle.mounted_unit_for(actor)
        self.assertIsInstance(horse, GiantRockHorse)
        self.assertEqual(horse.position, actor.position)
        self.assertEqual(len(battle.unit_cells(horse)), 6)
        self.assertFalse(skill.can_use(battle, actor)[0])
        horse.alive = False
        battle.cleanup_dead_units()
        self.assertTrue(actor.has_status("岩石巨马召回冷却"))
        for _ in range(4):
            battle.perform_action({"type": "end_turn"})
        self.assertTrue(skill.can_use(battle, actor)[0])
        destination = next(cell for cell in skill.destinations(battle, actor)
                           if cell.x >= 5 and cell.y == 3)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for choice in (max(standard, key=lambda item: item.score).payload,
                       simple_skill(battle, actor, action),
                       tendency_skill(battle, actor, action)):
            self.assertIsNotNone(choice)
            self.assertTrue(skill.can_use(battle, actor, choice)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": destination.x,
                               "y": destination.y})
        self.settle(battle)
        horse = next(unit for unit in battle.all_units() if isinstance(unit, GiantRockHorse))
        self.assertEqual((horse.stat("attack"), horse.stat("defense"),
                          horse.stat("speed"), horse.current_hp), (0, 7, 4, 1))
        self.assertEqual(len(battle.unit_cells(horse)), 6)
        self.assertTrue(horse.has_flying)
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.move_unit(actor, destination)
        self.assertEqual(actor.mounted_on_unit_id, horse.unit_id)
        horse.alive = False
        battle.cleanup_dead_units()
        self.assertTrue(actor.has_status("岩石巨马召回冷却"))
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(battle.active_turn_unit_id, actor.unit_id)
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(battle.active_turn_unit_id, actor.unit_id)
        self.assertTrue(skill.can_use(battle, actor)[0])

    def test_super_large_pierce_has_five_cells(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("super_large_pierce")
        self.assertEqual(skill.line_length, 5)
        self.assertTrue(any(len(cells) == 5 for cells in skill.patterns(battle, actor)))
        cells = next(cells for cells in skill.patterns(battle, actor)
                     if enemy.position in cells)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for choice in (max(standard, key=lambda item: item.score).payload,
                       simple_skill(battle, actor, action),
                       tendency_skill(battle, actor, action)):
            self.assertIsNotNone(choice)
            self.assertTrue(skill.can_use(battle, actor, choice)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [cell.to_dict() for cell in cells]})
        self.settle(battle)
        self.assertLess(enemy.current_hp, 30)

    def test_slash_and_axe_damage_and_axe_removes_terrain(self):
        for code in ("mountain_collapse_slash", "mountain_axe"):
            with self.subTest(code=code):
                battle, actor, enemy = self.board()
                skill = actor.get_skill(code)
                cells = next(cells for cells in skill.patterns(battle, actor)
                             if enemy.position in cells and actor.position not in cells)
                if code == "mountain_axe":
                    battle.blocked_cells.add((6, 3))
                    enemy.magic_immunity = True
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == skill.code)
                standard = build_skill_candidates(battle, actor, action,
                                                  difficulty_profile("standard"), instant_only=False)
                self.assertTrue(standard)
                for choice in (max(standard, key=lambda item: item.score).payload,
                               simple_skill(battle, actor, action),
                               tendency_skill(battle, actor, action)):
                    self.assertIsNotNone(choice)
                    self.assertTrue(skill.can_use(battle, actor, choice)[0])
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": skill.code,
                                       "cells": [cell.to_dict() for cell in cells]})
                self.settle(battle)
                self.assertLess(enemy.current_hp, 30)
                if code == "mountain_axe":
                    self.assertNotIn((6, 3), battle.blocked_cells)

    def test_axe_ai_counts_each_intersecting_terrain_field_once(self):
        battle, actor, enemy = self.board()
        # Leave four cells to the right of the mounted knight on this board.
        battle.move_unit(battle.mounted_unit_for(actor), Position(2, 3))
        self.assertEqual(actor.position, Position(2, 3))
        axe = actor.get_skill("mountain_axe")
        cells = next(line for line in axe.patterns(battle, actor)
                     if enemy.position in line and len(line) == 4)
        payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": axe.code,
                   "cells": [cell.to_dict() for cell in cells]}
        baseline = axe.ai_payload_value(battle, actor, payload)
        outside = MagusIceWall(enemy.unit_id, [Position(1, 1)])
        battle.add_field_effect(outside, source=enemy)
        self.assertEqual(axe.ai_payload_value(battle, actor, payload), baseline)
        free = [cell for cell in cells if cell != enemy.position]
        wall = MagusIceWall(enemy.unit_id, free[:2])
        battle.add_field_effect(wall, source=enemy)
        self.assertEqual(axe.ai_payload_value(battle, actor, payload), baseline + 30)
        battle.add_field_effect(MagusIceWall(enemy.unit_id, free[2:]), source=enemy)
        self.assertEqual(axe.ai_payload_value(battle, actor, payload), baseline + 60)
        action = next(entry for entry in battle.action_snapshot_for(actor)["actions"]
                      if entry.get("code") == axe.code)
        self.assertTrue(build_skill_candidates(battle, actor, action,
                                               difficulty_profile("standard"), instant_only=False))
        self.assertIn(wall, battle.field_effects)
        self.assertIn(outside, battle.field_effects)

    def test_knight_skill_damage_can_reset_ultimate_without_hurting_attacker(self):
        battle, actor, enemy = self.board()
        battle.clear_mounted_state(actor)
        actor.position, enemy.position = Position(3, 3), Position(5, 3)
        enemy.max_health = enemy.current_hp = 30
        ultimate = actor.get_skill("ancient_magnitude")
        ultimate.uses_this_battle = 1
        actor.max_health = actor.current_hp = 20
        with mock.patch.object(battle, "roll_chance", return_value=True) as coin:
            battle.resolve_damage(DamageContext(
                source=enemy, target=actor, attack_power=6, is_skill=True,
                action_name="来袭技能", tags={"skill"}))
        coin.assert_called_once_with(0.5, action_name="巨骑士重置大招硬币",
                                     beneficiary_player_id=actor.player_id)
        self.assertLess(actor.current_hp, 20)
        self.assertEqual(enemy.current_hp, 30)
        self.assertEqual(ultimate.uses_this_battle, 0)
        self.assertTrue(any("重置大招硬币为正面" in line for line in battle.logs))

    def test_lethal_basic_hit_on_ridden_horse_can_reset_owner_ultimate(self):
        # Use an attacker without the elite soldier's own suppression roll.
        battle, actor, enemy = self.board("bard")
        horse = battle.mounted_unit_for(actor)
        ultimate = actor.get_skill("ancient_magnitude")
        ultimate.uses_this_battle = 1
        with mock.patch.object(battle, "roll_chance", return_value=True) as coin:
            battle.resolve_damage(DamageContext(
                source=enemy, target=horse, attack_power=8, raw_damage=1, is_skill=False,
                action_name="来袭普攻", tags={"attack"}))
        coin.assert_called_once_with(0.5, action_name="巨骑士重置大招硬币",
                                     beneficiary_player_id=actor.player_id)
        self.assertFalse(horse.alive)
        self.assertEqual(ultimate.uses_this_battle, 0)
        self.assertEqual(enemy.current_hp, 30)

    def test_reset_only_follows_current_summoned_mount_and_rolls_per_hit(self):
        from wujiang.tactical.heroes.yasha_ship import YashaFourLegShip

        battle, actor, enemy = self.board()
        horse = battle.mounted_unit_for(actor)
        battle.clear_mounted_state(actor)
        horse.position = Position(0, 0)
        ship = YashaFourLegShip(actor.player_id)
        ship.mount_owner_id = actor.unit_id
        battle.add_unit(ship, actor.position)
        battle.set_mounted_state(actor, ship)
        ultimate = actor.get_skill("ancient_magnitude")
        ultimate.uses_this_battle = 1
        with mock.patch.object(battle, "roll_chance", side_effect=[False, True]) as coin:
            for target, uses in ((horse, 1), (ship, 1), (ship, 0)):
                battle.resolve_damage(DamageContext(
                    source=enemy, target=target, attack_power=0, raw_damage=0.25,
                    is_skill=True, action_name="连续来袭技能", tags={"skill"}))
                self.assertEqual(ultimate.uses_this_battle, uses)
        self.assertEqual(coin.call_count, 2)
        self.assertEqual(enemy.current_hp, 30)

    def test_reset_ignores_non_attack_damage_zero_loss_and_ai_probes(self):
        battle, actor, enemy = self.board()
        horse = battle.mounted_unit_for(actor)
        ultimate = actor.get_skill("ancient_magnitude")
        ultimate.uses_this_battle = 1
        with mock.patch.object(battle, "roll_chance") as coin:
            for skill, loss, probe in ((False, 0.25, False), (True, 0, False), (True, 0.25, True)):
                with mock.patch.object(battle, "_ai_probe_active", probe, create=True):
                    battle.resolve_damage(DamageContext(
                        source=enemy, target=horse, attack_power=1, raw_damage=loss,
                        is_skill=skill, action_name="重置条件检查"))
            coin.assert_not_called()
        self.assertEqual(ultimate.uses_this_battle, 1)
        self.assertEqual(enemy.current_hp, 30)


if __name__ == "__main__":
    unittest.main()
