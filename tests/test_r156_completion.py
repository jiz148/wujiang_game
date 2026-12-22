"""R156 source-and-answer focused formal scenarios."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, QueuedAction
from wujiang.tactical.heroes.hisoka_completion import HisokaMirageLink, HisokaNarakaTrap
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.rooms.ai import build_reaction_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_reaction
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_reaction


class R156Completion(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r156", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(5, 3)
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(24):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R156 chain did not settle")

    def test_exact_kit_and_three_step_player_path(self):
        battle, actor, enemy = self.board()
        self.assertEqual([skill.code for skill in actor.skills if skill.code.startswith("hisoka_")],
                         ["hisoka_stick", "hisoka_poker_bomb", "hisoka_thread",
                          "hisoka_naraka", "hisoka_circus_mirage"])
        self.assertTrue(actor.has_status("西索敌轮机动"))
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "hisoka_thread")
        self.assertEqual("unit_path", action["preview"]["selection"]["mode"])
        path = [Position(6, 3), Position(6, 4), Position(6, 5)]
        payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": "hisoka_thread",
                   "target_unit_id": enemy.unit_id, "path": [cell.to_dict() for cell in path]}
        self.assertTrue(actor.get_skill("hisoka_thread").can_use(battle, actor, payload)[0])
        self.assertFalse(actor.get_skill("hisoka_thread").can_use(
            battle, actor, {**payload, "path": [path[0].to_dict()]})[0])
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(path[-1], enemy.position)
        self.assertEqual(enemy.max_health, enemy.current_hp)

    def test_trap_is_fixed_single_use_and_damage_source_is_trap(self):
        battle, actor, enemy = self.board()
        cell = Position(6, 3)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hisoka_naraka", "x": cell.x, "y": cell.y})
        trap = next(effect for effect in battle.field_effects if isinstance(effect, HisokaNarakaTrap))
        self.assertEqual(cell, trap.cell)
        enemy.position = cell
        seen = []
        original = battle.resolve_damage

        def capture(ctx):
            if ctx.action_name == "奈落陷阱":
                seen.append((ctx.source.unit_id, ctx.ignore_shield, ctx.attack_power, ctx.raw_damage))
            return original(ctx)

        battle.resolve_damage = capture
        self.assertEqual(1, battle.active_player)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertTrue(seen)
        self.assertEqual({(trap.trap_source.unit_id, True, actor.stat("attack"), None)}, set(seen))
        self.assertLess(enemy.current_hp, enemy.max_health)
        self.assertFalse(any(isinstance(effect, HisokaNarakaTrap) for effect in battle.field_effects))

    def test_copy_has_shared_mana_and_preserves_skill_uses(self):
        battle, actor, enemy = self.board()
        actor.get_skill("hisoka_stick").uses_this_battle = 2
        actor.get_skill("hisoka_stick").uses_this_turn = 1
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hisoka_circus_mirage", "x": 2, "y": 3})
        copy = next(unit for unit in battle.player_units(1) if unit is not actor)
        self.assertEqual(actor.name, copy.name)
        self.assertEqual(copy.position, Position(2, 3))
        self.assertFalse(copy.is_clone)
        self.assertTrue(copy.turn_ready)
        self.assertEqual(2, copy.get_skill("hisoka_stick").uses_this_battle)
        self.assertEqual(1, copy.get_skill("hisoka_stick").uses_this_turn)
        self.assertEqual(actor.get_skill("hisoka_circus_mirage").cooldown_remaining,
                         copy.get_skill("hisoka_circus_mirage").cooldown_remaining)
        actor.current_mana = 2
        self.assertEqual(2, copy.current_mana)
        copy.current_mana = 1
        self.assertEqual(1, actor.current_mana)

    def test_third_owner_turn_end_requires_player_choice(self):
        battle, actor, _ = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hisoka_circus_mirage", "x": 2, "y": 3})
        copy = next(unit for unit in battle.player_units(1) if unit is not actor)
        for _ in range(8):
            battle.perform_action({"type": "end_turn"})
            if battle.pending_damage_choice:
                break
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual("required_unit_selection", prompt["kind"])
        self.assertEqual({actor.unit_id, copy.unit_id}, set(prompt["options"]))
        battle.perform_action({"type": "damage_choice", "unit_id": prompt["unit_id"],
                               "target_unit_id": copy.unit_id})
        self.assertNotIn(copy.unit_id, battle.units)
        self.assertTrue(actor.alive)
        self.assertFalse(any(isinstance(effect, HisokaMirageLink) for effect in battle.field_effects))

    def test_enemy_turn_chain_move_is_ordinary_path_and_once(self):
        battle, actor, enemy = self.board()
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(2, battle.active_player)
        skill = actor.get_skill("hisoka_reactive_move")
        self.assertEqual("instant", actor.get_skill("hisoka_thread").timing)
        queued = QueuedAction(
            action_type="attack", actor_id=enemy.unit_id, display_name="敌普攻", speed=1,
            payload={"queued_resolution": True, "attack_cells": [actor.position.to_dict()],
                     "area_attack": True, "attack_cost": 0},
            target_unit_ids=[actor.unit_id], target_cells=[actor.position],
            source_player_id=2, hostile=True,
        )
        battle.present_reaction_window_or_resolve(queued)
        self.assertIsNotNone(battle.pending_chain)
        self.assertIn(skill.code, [option.action_code
                                   for option in battle.pending_chain.options_by_unit[actor.unit_id]])
        before = actor.position
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": skill.code, "x": 2, "y": 3})
        self.settle(battle)
        self.assertNotEqual(before, actor.position)
        self.assertFalse(skill.can_react_to(battle, actor, queued)[0])
        self.assertTrue(actor.get_skill("hisoka_thread").can_use(battle, actor)[0])

    def test_copy_created_off_turn_restores_active_skill_timing(self):
        battle, actor, enemy = self.board()
        battle.perform_action({"type": "end_turn"})
        self.assertEqual("instant", actor.get_skill("hisoka_thread").timing)
        queued = QueuedAction(
            action_type="attack", actor_id=enemy.unit_id, display_name="敌普攻", speed=1,
            payload={"queued_resolution": True, "attack_cells": [actor.position.to_dict()],
                     "area_attack": True, "attack_cost": 0},
            target_unit_ids=[actor.unit_id], target_cells=[actor.position],
            source_player_id=2, hostile=True,
        )
        battle.present_reaction_window_or_resolve(queued)
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "hisoka_circus_mirage", "x": 2, "y": 3})
        self.settle(battle)
        copy = next(unit for unit in battle.player_units(1) if unit is not actor)
        self.assertEqual("instant", copy.get_skill("hisoka_thread").timing)
        battle.perform_action({"type": "end_turn"})
        self.assertEqual("active", actor.get_skill("hisoka_thread").timing)
        self.assertEqual("active", copy.get_skill("hisoka_thread").timing)

    def test_three_ai_routes_give_full_skill_and_reaction_payloads(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "hisoka_circus_mirage")
                if route == "standard":
                    choices = build_skill_candidates(battle, actor, action,
                                                      difficulty_profile("standard"), instant_only=False)
                    self.assertTrue(choices)
                    payload = max(choices, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                self.assertTrue(actor.get_skill("hisoka_circus_mirage").can_use(battle, actor, payload)[0])
                battle.perform_action(payload)
                self.assertEqual(2, len(battle.player_units(1)))

                battle.perform_action({"type": "end_turn"})
                queued = QueuedAction(
                    action_type="attack", actor_id=enemy.unit_id, display_name="敌普攻", speed=1,
                    payload={"queued_resolution": True, "attack_cells": [actor.position.to_dict()],
                             "area_attack": True, "attack_cost": 0},
                    target_unit_ids=[actor.unit_id], target_cells=[actor.position],
                    source_player_id=2, hostile=True,
                )
                battle.present_reaction_window_or_resolve(queued)
                while battle.pending_chain.current_unit_id() != actor.unit_id:
                    battle.perform_action({"type": "chain_skip"})
                option = next(option.to_public_dict()
                              for option in battle.pending_chain.options_by_unit[actor.unit_id]
                              if option.action_code == "hisoka_reactive_move")
                if route == "standard":
                    choices = build_reaction_candidates(
                        battle, actor, queued, option, difficulty_profile("standard"))
                    self.assertTrue(choices)
                    reaction = max(choices, key=lambda item: item.score).payload
                elif route == "simple":
                    reaction = simple_reaction(battle, actor, [option], "simple")
                else:
                    reaction = tendency_reaction(battle, actor, [option], "tendency")
                self.assertEqual("hisoka_reactive_move", reaction["action_code"])
                battle.perform_action(reaction)
                self.settle(battle)
                self.assertNotEqual(Position(3, 3), actor.position)
