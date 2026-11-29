"""R112 answered space marks and movement seal."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.heroes.tenmon_space import TenmonSpaceField
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R112SpaceRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r112", "elite_soldier")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(3, 2)
        enemy.max_health = enemy.current_hp = 30
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("连锁未能结束")

    def test_attack_marks_and_seals_space_from_declaration(self):
        battle, actor, enemy = self.board()
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        field = next(effect for effect in battle.field_effects
                     if isinstance(effect, TenmonSpaceField))
        self.assertIn(enemy.position, field.marked)
        self.assertIn(enemy.position, field.locked)
        self.assertEqual(field.marked[enemy.position], 4)
        self.assertEqual(field.locked[enemy.position], 4)
        self.assertFalse(battle.terrain_step_allowed(enemy, Position(3, 2),
                                                     Position(4, 2), skill_displacement=True))
        enemy.has_flying = True
        self.assertFalse(battle.terrain_step_allowed(enemy, Position(3, 2),
                                                     Position(4, 2)))
        entrant = create_hero("elite_soldier", 2)
        self.assertFalse(battle.can_place_unit(entrant, enemy.position))
        self.settle(battle)

    def test_area_mark_edge_three_ai_and_conditional_mana(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(5, 2)
        fist = actor.get_skill("tenmon_space_fist")
        cells = next(cells for cells in fist.patterns(battle, actor)
                     if enemy.position in cells and actor.position not in cells)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": fist.code,
                               "cells": [cell.to_dict() for cell in cells]})
        self.settle(battle)
        field = next(effect for effect in battle.field_effects
                     if isinstance(effect, TenmonSpaceField))
        self.assertEqual(set(cells), set(field.marked))
        self.assertFalse(field.locked)
        edge = actor.get_skill("tenmon_space_edge")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == edge.code)
        self.assertTrue(action["preview"]["cells"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for choice in (max(standard, key=lambda item: item.score).payload,
                       simple_skill(battle, actor, action),
                       tendency_skill(battle, actor, action)):
            self.assertIsNotNone(choice)
            self.assertTrue(edge.can_use(battle, actor, choice)[0])
        destination = next(cell for cell in edge.destinations(battle, actor)
                           if cell != enemy.position)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": edge.code,
                               "x": destination.x, "y": destination.y})
        self.settle(battle)
        self.assertEqual(actor.position, destination)
        before = actor.current_mana
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertGreater(actor.current_mana, before)

    def test_twist_moves_selected_space_and_occupant_until_board_edge(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("tenmon_space_twist")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertEqual(action["preview"]["selection"]["mode"], "cell_direction")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 3, "y": 2,
                               "direction": {"dx": 1, "dy": 0}})
        self.settle(battle)
        self.assertEqual(enemy.position, Position(7, 2))
        field = next(effect for effect in battle.field_effects
                     if isinstance(effect, TenmonSpaceField))
        self.assertIn(Position(7, 2), field.marked)
        self.assertNotIn(Position(3, 2), field.marked)

    def test_twist_collision_chains_both_units_and_ai_choices(self):
        battle, actor, enemy = self.board()
        blocker = create_hero("elite_soldier", 2)
        blocker.max_health = blocker.current_hp = 30
        battle.add_unit(blocker, Position(5, 2))
        skill = actor.get_skill("tenmon_space_twist")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(any(item.score > 0 for item in standard))
        for choice in (max(standard, key=lambda item: item.score).payload,
                       simple_skill(battle, actor, action),
                       tendency_skill(battle, actor, action)):
            self.assertIsNotNone(choice)
            self.assertTrue(skill.can_use(battle, actor, choice)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 3, "y": 2,
                               "direction": {"dx": 1, "dy": 0}})
        self.settle(battle)
        self.assertEqual(enemy.position, Position(4, 2))
        self.assertLess(enemy.current_hp, 30)
        self.assertLess(blocker.current_hp, 30)

    def test_adjacent_marked_cells_move_as_one_space(self):
        battle, actor, enemy = self.board()
        ally = create_hero("elite_soldier", 1)
        battle.add_unit(ally, Position(4, 2))
        field = TenmonSpaceField(actor)
        field.mark([Position(3, 2), Position(4, 2)])
        battle.add_field_effect(field, source=actor)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "tenmon_space_twist", "x": 3, "y": 2,
                               "direction": {"dx": 0, "dy": 1}})
        self.settle(battle)
        self.assertEqual(enemy.position, Position(3, 7))
        self.assertEqual(ally.position, Position(4, 7))
        self.assertEqual(set(field.marked), {Position(3, 7), Position(4, 7)})

    def test_mark_and_seal_expire_after_four_owner_turn_ends(self):
        battle, actor, enemy = self.board()
        field = TenmonSpaceField(actor)
        field.mark([enemy.position], attack=True)
        battle.add_field_effect(field, source=actor)
        for remaining in (3, 2, 1, 0):
            self.assertEqual(battle.active_turn_unit_id, actor.unit_id)
            battle.perform_action({"type": "end_turn"})
            if remaining:
                self.assertEqual(field.locked[enemy.position], remaining)
                battle.perform_action({"type": "end_turn"})
        self.assertNotIn(field, battle.field_effects)


if __name__ == "__main__":
    unittest.main()
