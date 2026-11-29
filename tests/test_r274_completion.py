"""R274 newly answered attack exchange and per-unit recovery while hidden."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import tests.test_r274_partial as r274_partial
from wujiang.tactical.rooms.ai import build_move_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import _move_payload as simple_move
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import _move as tendency_move
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice


class R274AnsweredRules(unittest.TestCase):
    def test_satan_exchanges_effective_stats_and_reverses_next_turn(self):
        battle, actor, _ = r274_partial.R274ConfirmedOrigin.ring_board()
        skill = actor.get_skill("hupa_satan")
        self.assertEqual((1, 5), (actor.stat("attack"), actor.stat("defense")))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        r274_partial.R274ConfirmedOrigin.finish_chain(battle)
        self.assertEqual((5, 1), (actor.stat("attack"), actor.stat("defense")))
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(actor.unit_id, battle.current_turn_slot_unit_id())
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        r274_partial.R274ConfirmedOrigin.finish_chain(battle)
        self.assertEqual((1, 5), (actor.stat("attack"), actor.stat("defense")))

    def test_basic_attack_recovery_after_real_damage(self):
        battle, actor, enemies = r274_partial.R274ConfirmedOrigin.ring_board()
        enemy = enemies[0]
        enemy.max_health = enemy.current_hp = 20
        actor.current_mana = 0
        actor.current_hp = 0.5
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id,
                               "x": enemy.position.x, "y": enemy.position.y})
        r274_partial.R274ConfirmedOrigin.finish_chain(battle)
        self.assertLess(enemy.current_hp, 20)
        self.assertEqual(1, actor.current_mana)
        self.assertEqual(0.75, actor.current_hp)

    def test_three_ai_routes_offer_legal_satan(self):
        battle, actor, enemies = r274_partial.R274ConfirmedOrigin.ring_board()
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "hupa_satan")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(actor.get_skill("hupa_satan").can_use(battle, actor, payload)[0])

    def test_cannon_two_click_area_and_connected_repeat_count(self):
        battle, actor, enemies = r274_partial.R274ConfirmedOrigin.ring_board(extra_enemy=True)
        skill = actor.get_skill("hupa_satan_cannon")
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 20
        area = next(area for area in skill.patterns(battle, actor)
                    if set(enemy.position for enemy in enemies).issubset(area))
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": skill.code,
                   "cells": [area[0].to_dict(), area[-1].to_dict()]}
        self.assertEqual(10, len(skill.chosen_cells(battle, actor, payload)))
        self.assertEqual(2, skill.connected_occupied_count(battle, area))
        self.assertTrue(skill.can_use(battle, actor, payload)[0])
        actor.current_mana = 0
        actor.current_hp = 0.5
        battle.perform_action(payload)
        for _ in range(20):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip",
                                   "unit_id": battle.pending_chain.current_unit_id()})
        self.assertIsNone(battle.pending_chain)
        self.assertTrue(all(enemy.current_hp < 20 for enemy in enemies))
        self.assertEqual(0, actor.attacks_used)
        self.assertEqual(1, skill.uses_this_turn)
        self.assertGreaterEqual(actor.current_mana, 2)

    def test_three_ai_routes_offer_cannon_area(self):
        battle, actor, _ = r274_partial.R274ConfirmedOrigin.ring_board(extra_enemy=True)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "hupa_satan_cannon")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(actor.get_skill("hupa_satan_cannon").can_use(battle, actor, payload)[0])

    def test_four_body_cells_move_once_each_and_share_one_actor(self):
        battle, actor, _ = r274_partial.R274ConfirmedOrigin.ring_board()
        trait = next(item for item in actor.traits if item.name == "胡帕分格移动")
        self.assertEqual(4, len(battle.unit_cells(actor)))
        for expected in range(1, 5):
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item["code"] == "move")
            self.assertTrue(action["available"])
            source, destination = next((source, destination)
                                       for source, destination in trait.normal_move_patterns(battle, actor)
                                       if source not in {trait._absolute_cells(actor)[index]
                                                         for index in trait.used_cells})
            battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                                   "source_cell": [source.to_dict()],
                                   "x": destination.x, "y": destination.y})
            r274_partial.R274ConfirmedOrigin.finish_chain(battle)
            self.assertEqual(expected, actor.normal_move_actions_used)
            self.assertEqual(4, len(battle.unit_cells(actor)))
            self.assertIn(actor.position, battle.unit_cells(actor))
        self.assertEqual(4, len(trait.used_cells))
        self.assertFalse(next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item["code"] == "move")["available"])
        self.assertEqual(0, actor.attacks_used)

    def test_three_ai_routes_offer_legal_individual_body_move(self):
        battle, actor, _ = r274_partial.R274ConfirmedOrigin.ring_board()
        snapshot = battle.action_snapshot_for(actor)
        action = next(item for item in snapshot["actions"] if item["code"] == "move")
        standard = build_move_candidates(battle, actor, action,
                                         difficulty_profile("standard"))
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_move(battle, actor, snapshot),
                        tendency_move(battle, actor, snapshot, away=False)):
            self.assertIsNotNone(payload)
            self.assertEqual("move", battle.build_queued_action(payload).action_type)

    def test_giant_stealth_break_bursts_before_original_attack(self):
        battle, actor, enemies = r274_partial.R274ConfirmedOrigin.ring_board(extra_enemy=True)
        enemies[1].position = Position(4, 5)
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 20
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hupa_giant_evil"})
        r274_partial.R274ConfirmedOrigin.finish_chain(battle)
        self.assertTrue(actor.is_stealthed())
        self.assertEqual(4, actor.stat("speed"))
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemies[0].unit_id,
                               "x": enemies[0].position.x, "y": enemies[0].position.y})
        prompt = battle.pending_damage_choice
        self.assertEqual("required_unit_selection", prompt["kind"])
        self.assertEqual({enemy.unit_id for enemy in enemies}, set(prompt["options"]))
        for route in (standard_choice, simple_choice, tendency_choice):
            self.assertIn(route(battle)["target_unit_id"], prompt["options"])
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": enemies[0].unit_id})
        self.assertEqual("巨神邪力现身爆发", battle.pending_chain.queued_action.display_name)
        for _ in range(24):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip",
                                   "unit_id": battle.pending_chain.current_unit_id()})
        self.assertIsNone(battle.pending_chain)
        self.assertFalse(actor.is_stealthed())
        self.assertEqual(1, actor.attacks_used)
        self.assertTrue(all(enemy.current_hp < 20 for enemy in enemies))

    def test_giant_stealth_expiry_bursts_before_turn_ends(self):
        battle, actor, enemies = r274_partial.R274ConfirmedOrigin.ring_board()
        enemy = enemies[0]
        enemy.max_health = enemy.current_hp = 20
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hupa_giant_evil"})
        r274_partial.R274ConfirmedOrigin.finish_chain(battle)
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
        self.assertEqual("required_unit_selection", battle.pending_damage_choice["kind"])
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.assertEqual("巨神邪力现身爆发", battle.pending_chain.queued_action.display_name)
        r274_partial.R274ConfirmedOrigin.finish_chain(battle)
        self.assertFalse(actor.is_stealthed())
        self.assertLess(enemy.current_hp, 20)
        self.assertEqual(enemy.unit_id, battle.current_turn_unit().unit_id)

    def test_body_move_preview_does_not_reveal_hidden_enemy_cell(self):
        battle, actor, enemies = r274_partial.R274ConfirmedOrigin.ring_board()
        enemy = enemies[0]
        enemy.add_status(InvincibleUntilActionStatus(), source=enemy)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item["code"] == "move")
        hidden_cell = enemy.position.to_dict()
        self.assertTrue(any(pattern[1] == hidden_cell for pattern
                            in action["preview"]["selection"]["patterns"]))
        source = next(pattern[0] for pattern in action["preview"]["selection"]["patterns"]
                      if pattern[1] == hidden_cell)
        with self.assertRaises(Exception):
            battle.build_queued_action({"type": "move", "unit_id": actor.unit_id,
                                        "source_cell": [source],
                                        "x": hidden_cell["x"], "y": hidden_cell["y"]})

    def test_all_visible_body_move_preview_pairs_are_declared_legal(self):
        battle, actor, _ = r274_partial.R274ConfirmedOrigin.ring_board()
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item["code"] == "move")
        patterns = action["preview"]["selection"]["patterns"]
        self.assertGreater(len(patterns), 30)
        for source, end in patterns:
            with self.subTest(source=source, end=end):
                queued = battle.build_queued_action({
                    "type": "move", "unit_id": actor.unit_id,
                    "source_cell": [source], "x": end["x"], "y": end["y"]})
                self.assertEqual("move", queued.action_type)


if __name__ == "__main__":
    unittest.main()
