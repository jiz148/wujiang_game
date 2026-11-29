"""R278 answered friendly purification and ultimate scenarios."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, QueuedAction
from wujiang.tactical.heroes.common import FlagStatus, StatModifierStatus
from wujiang.tactical.heroes.invisible_assassin import AssassinSmokeField, AssassinUltimateField
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import build_reaction_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_reaction
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_reaction


class R278Completion(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r278", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(5, 2)
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(24):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R278 chain did not settle")

    def test_friendly_soul_removes_all_negative_statuses_but_keeps_buff(self):
        battle, actor, _ = self.board()
        actor.add_status(StatModifierStatus("自施代价", attack_delta=-1), source=actor)
        actor.add_status(StatModifierStatus("混合状态", attack_delta=1, defense_delta=-1), source=actor)
        actor.add_status(StatModifierStatus("纯增益", attack_delta=1), source=actor)
        actor.add_status(FlagStatus("缠绕", "cannot_move"), source=actor)
        field = AssassinSmokeField(actor.player_id, [actor.position], battle.round_number + 2)
        battle.add_field_effect(field)
        self.assertTrue(actor.cannot_move)
        skill = actor.get_skill("assassin_soul_cleanse")
        self.assertIn(actor.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": actor.unit_id})
        self.settle(battle)
        self.assertFalse(actor.has_status("自施代价"))
        self.assertFalse(actor.has_status("混合状态"))
        self.assertFalse(actor.has_status("缠绕"))
        self.assertTrue(actor.has_status("纯增益"))
        self.assertFalse(actor.cannot_move)
        self.assertIn(field, battle.field_effects)

    def test_three_ai_routes_choose_real_friendly_cleanse(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, _ = self.board()
                actor.add_status(StatModifierStatus("自施代价", attack_delta=-1,
                                                    defense_delta=-1, speed_delta=-1), source=actor)
                actor.add_status(FlagStatus("缠绕", "cannot_move"), source=actor)
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "assassin_soul_cleanse")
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
                self.assertEqual(actor.unit_id, payload["target_unit_id"])
                battle.perform_action(payload)
                self.assertFalse(actor.cannot_move)

    def test_ultimate_two_owner_turns_four_chainable_attacks_and_original_return(self):
        battle, actor, enemy = self.board()
        enemy.current_hp = enemy.max_health = 30
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "invisible_ultimate"})
        self.assertTrue(actor.banished)
        self.assertFalse(battle.unit_can_be_selected(actor, actor=enemy)[0])
        field = next(effect for effect in battle.field_effects
                     if isinstance(effect, AssassinUltimateField))
        self.assertEqual(Position(2, 2), field.origin)
        reaction_windows = 0
        for _ in range(30):
            if battle.pending_chain:
                reaction_windows += 1
                battle.perform_action({"type": "chain_skip"})
            else:
                battle.perform_action({"type": "end_turn"})
            if not actor.banished:
                break
        self.assertFalse(actor.banished)
        self.assertEqual(Position(2, 2), actor.position)
        self.assertEqual(4, reaction_windows)
        self.assertEqual(4, sum("受到 0.25 点伤害" in line for line in battle.logs))
        self.assertFalse(any(isinstance(effect, AssassinUltimateField)
                             for effect in battle.field_effects))

    def test_ultimate_blocked_origin_requires_choice_by_three_ai_routes(self):
        for route, decide in (("standard", standard_choice), ("simple", simple_choice),
                              ("tendency", tendency_choice)):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                enemy.current_hp = enemy.max_health = 30
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": "invisible_ultimate"})
                enemy.position = Position(2, 2)
                for _ in range(30):
                    if battle.pending_chain:
                        battle.perform_action({"type": "chain_skip"})
                    else:
                        battle.perform_action({"type": "end_turn"})
                    if battle.pending_damage_choice:
                        break
                prompt = battle.pending_damage_choice
                self.assertIsNotNone(prompt)
                self.assertEqual("required_placement", prompt["kind"])
                self.assertTrue(actor.banished)
                action = decide(battle)
                self.assertIn(action["target_unit_id"], prompt["options"])
                battle.perform_action(action)
                self.assertFalse(actor.banished)
                self.assertNotEqual(Position(2, 2), actor.position)

    def test_three_ai_routes_formally_cast_ultimate(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "invisible_ultimate")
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
                battle.perform_action(payload)
                self.assertTrue(actor.banished)

    def test_three_ai_routes_react_with_ultimate(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                battle.perform_action({"type": "end_turn"})
                queued = QueuedAction(
                    action_type="attack", actor_id=enemy.unit_id, display_name="敌方普攻", speed=1,
                    payload={"queued_resolution": True, "attack_cells": [actor.position.to_dict()],
                             "area_attack": True, "attack_cost": 0},
                    target_unit_ids=[actor.unit_id], target_cells=[actor.position],
                    source_player_id=2, hostile=True,
                )
                battle.present_reaction_window_or_resolve(queued)
                option = next(item.to_public_dict()
                              for item in battle.pending_chain.options_by_unit[actor.unit_id]
                              if item.action_code == "invisible_ultimate")
                if route == "standard":
                    candidates = build_reaction_candidates(
                        battle, actor, queued, option, difficulty_profile("standard"))
                    self.assertTrue(candidates)
                    reaction = max(candidates, key=lambda item: item.score).payload
                elif route == "simple":
                    reaction = simple_reaction(battle, actor, [option], "simple")
                else:
                    reaction = tendency_reaction(battle, actor, [option], "tendency")
                self.assertEqual("invisible_ultimate", reaction["action_code"])
                battle.perform_action(reaction)
                self.assertTrue(actor.banished)
