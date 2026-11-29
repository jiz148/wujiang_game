"""R122 answered movement recording and barrier instant-move checks."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, QueuedAction
from wujiang.tactical.heroes.guardian_tianwei import FiveTigerPrisonStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai import build_reaction_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_reaction
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_reaction

from test_r122_partial import R122ConfirmedRitualRules


class R122Completion(unittest.TestCase):
    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R122 连锁未在20次选择内完成")

    @staticmethod
    def barrier_board():
        battle, actor, enemy = R122ConfirmedRitualRules().board(decline_barrier=False)
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": "use"})
        return battle, actor, enemy

    def test_barrier_appears_only_on_its_owners_turn_start(self):
        battle, actor, enemy = R122ConfirmedRitualRules().board()
        barrier = actor.get_skill("ritual_barrier")
        ally = create_hero("elite_soldier", 1)
        battle.add_unit(ally, Position(4, 4))
        before = actor.current_mana
        barrier.on_any_turn_start(battle, ally)
        self.assertIsNone(battle.pending_damage_choice)
        self.assertEqual(actor.current_mana, before)

    def test_prison_status_hides_unpayable_normal_move_from_ai(self):
        battle, _, enemy = R122ConfirmedRitualRules().board()
        enemy.add_status(FiveTigerPrisonStatus())
        enemy.current_mana = 1
        move = next(item for item in battle.action_snapshot_for(enemy)["actions"]
                    if item.get("code") == "move")
        self.assertFalse(move["available"])
        self.assertFalse(enemy.get_status("五虎牢").can_use_normal_move(battle, enemy)[0])

    def test_instant_moves_share_total_speed_budget_and_record_each_step(self):
        battle, actor, _ = self.barrier_board()
        skill = actor.get_skill("ritual_barrier_move")
        self.assertEqual(skill.chain_speed, 3)
        self.assertEqual(actor.normal_move_distance(), 4)
        for cell in (Position(3, 2), Position(4, 2), Position(5, 2), Position(6, 2)):
            self.assertIn(cell, skill.destinations(battle, actor))
            battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                   "skill_code": skill.code, "x": cell.x, "y": cell.y})
        self.assertEqual(actor.normal_move_steps_used, 4)
        self.assertEqual(actor.normal_move_actions_used, 4)
        self.assertEqual(actor.ritual_directions, "→→→→")
        self.assertEqual(actor.remaining_normal_move_distance(battle), 0)
        self.assertFalse(skill.can_use(battle, actor)[0])
        self.assertFalse(skill.preview(battle, actor)["cells"])

    def test_normal_and_instant_move_share_same_budget(self):
        battle, actor, _ = self.barrier_board()
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 3, "y": 2,
                               "path": [Position(3, 2).to_dict()]})
        skill = actor.get_skill("ritual_barrier_move")
        self.assertEqual(actor.remaining_normal_move_distance(battle), 3)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 6, "y": 2})
        self.assertEqual(actor.normal_move_steps_used, 4)
        self.assertFalse(skill.destinations(battle, actor))

    def test_instant_movement_can_react_and_cannot_be_chained(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.barrier_board()
                skill = actor.get_skill("ritual_barrier_move")
                queued = QueuedAction(
                    action_type="attack", actor_id=enemy.unit_id, display_name="敌方普攻",
                    speed=1, payload={"queued_resolution": True,
                                      "attack_cells": [actor.position.to_dict()],
                                      "area_attack": True, "attack_cost": 0},
                    target_unit_ids=[actor.unit_id], target_cells=[actor.position],
                    source_player_id=2, hostile=True,
                )
                battle.present_reaction_window_or_resolve(queued)
                self.assertIsNotNone(battle.pending_chain)
                option = next(item.to_public_dict()
                              for item in battle.pending_chain.options_by_unit[actor.unit_id]
                              if item.action_code == skill.code)
                if route == "standard":
                    candidates = build_reaction_candidates(
                        battle, actor, queued, option, difficulty_profile("standard"))
                    self.assertTrue(candidates)
                    payload = max(candidates, key=lambda candidate: candidate.score).payload
                elif route == "simple":
                    payload = simple_reaction(battle, actor, [option], "simple")
                else:
                    payload = tendency_reaction(battle, actor, [option], "tendency")
                self.assertEqual(payload["action_code"], skill.code)
                before_hp = actor.current_hp
                before_position = actor.position
                battle.perform_action(payload)
                self.settle(battle)
                self.assertNotEqual(actor.position, before_position)
                self.assertEqual(actor.current_hp, before_hp)
                self.assertGreater(actor.normal_move_steps_used, 0)

    def test_three_ai_routes_formally_use_instant_movement(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, _ = self.barrier_board()
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "ritual_barrier_move")
                if route == "standard":
                    choices = build_skill_candidates(battle, actor, action,
                                                     difficulty_profile("standard"), instant_only=False)
                    self.assertTrue(choices)
                    payload = max(choices, key=lambda choice: choice.score).payload
                elif route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                old = actor.position
                battle.perform_action(payload)
                self.assertNotEqual(actor.position, old)
                self.assertGreater(actor.normal_move_steps_used, 0)

    def test_two_unlimited_range_damage_rituals_use_saved_conditions(self):
        for code, condition in (("ritual_eight", "→↗↑↖←↙↓↘"),
                                ("ritual_dragons", "↘←↑→↓")):
            with self.subTest(code=code):
                battle, actor, enemy = R122ConfirmedRitualRules().board()
                actor.ritual_directions = condition
                enemy.current_hp = enemy.max_health = 20
                skill = actor.get_skill(code)
                area = next(cells for cells in skill.patterns(battle, actor)
                            if enemy.position in cells)
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": code,
                                       "cells": [cell.to_dict() for cell in area]})
                self.settle(battle)
                self.assertLess(enemy.current_hp, 20)
                self.assertEqual(actor.ritual_directions, "")

    def test_three_ai_routes_formally_cast_every_conditional_ritual(self):
        conditions = (("ritual_shikigami", "→↙↙→↑"),
                      ("ritual_airflow", "↑↓←→"),
                      ("ritual_eight", "→↗↑↖←↙↓↘"),
                      ("ritual_dragons", "↘←↑→↓"),
                      ("ritual_world", "↓↖↗↘↙↑↑↓←→"))
        for code, condition in conditions:
            for route in ("standard", "simple", "tendency"):
                with self.subTest(code=code, route=route):
                    battle, actor, enemy = R122ConfirmedRitualRules().board()
                    actor.ritual_directions = condition
                    enemy.max_health = enemy.current_hp = 20
                    action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                                  if item.get("code") == code)
                    if route == "standard":
                        options = build_skill_candidates(battle, actor, action,
                                                         difficulty_profile("standard"), instant_only=False)
                        self.assertTrue(options)
                        payload = max(options, key=lambda option: option.score).payload
                    elif route == "simple":
                        payload = simple_skill(battle, actor, action)
                    else:
                        payload = tendency_skill(battle, actor, action)
                    self.assertIsNotNone(payload)
                    self.assertTrue(actor.get_skill(code).can_use(battle, actor, payload)[0])
                    battle.perform_action(payload)
                    self.settle(battle)
                    self.assertEqual(actor.ritual_directions, "")
                    if code == "ritual_shikigami":
                        self.assertTrue(any(unit.hero_code == "ritual_shikigami"
                                            for unit in battle.player_units(1)))
                    elif code == "ritual_world":
                        self.assertFalse(enemy.alive)
                    else:
                        self.assertLess(enemy.current_hp, 20)


if __name__ == "__main__":
    unittest.main()
