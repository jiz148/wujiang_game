"""Answered R276 personal dismiss and committed pleading refund."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.ai_policy import object_owned_optional_choice
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import build_reaction_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_reaction
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_reaction


class R276DefensePartial(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r276", "excel_r289")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "end_turn"})
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_damage_choice is not None:
                prompt = battle.pending_damage_choice
                battle.perform_action({"type": "damage_choice", "unit_id": prompt["unit_id"],
                                       "target_unit_id": "decline"})
                continue
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("Goblin reaction did not settle")

    def test_dismiss_protects_self_and_gives_enemy_two_mana_without_refund(self):
        battle, actor, enemy = self.board()
        enemy.current_mana = 2
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "meteor_swallow", "target_unit_id": actor.unit_id,
                               "choice_code": "paid"})
        self.assertIn("goblin_dismiss", [option.action_code for option
                      in battle.pending_chain.options_by_unit[actor.unit_id]])
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_dismiss"})
        self.settle(battle)
        self.assertEqual(actor.current_hp, 1)
        self.assertEqual(enemy.current_mana, 3)
        self.assertEqual(enemy.get_skill("meteor_swallow").uses_this_battle, 1)

    def test_beg_refunds_paid_skill_and_blocks_next_hostile_damage(self):
        battle, actor, enemy = self.board()
        enemy.current_mana = 3
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "meteor_swallow", "target_unit_id": actor.unit_id,
                               "choice_code": "paid"})
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_beg"})
        self.settle(battle)
        self.assertEqual((actor.current_hp, enemy.current_mana), (1, 3))
        self.assertEqual(enemy.get_skill("meteor_swallow").uses_this_battle, 0)
        guard = actor.get_status("求饶保护")
        self.assertIsNotNone(guard)
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            attack_power=0, raw_damage=1,
                                            is_skill=False, action_name="后续敌方伤害"))
        self.assertEqual(actor.current_hp, 1)
        battle.perform_action({"type": "end_turn"})
        self.assertIsNotNone(actor.get_status("求饶保护"))
        battle.perform_action({"type": "end_turn"})
        self.assertIsNone(actor.get_status("求饶保护"))

    def test_three_ai_routes_can_choose_personal_dismiss(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                                       "skill_code": "meteor_swallow",
                                       "target_unit_id": actor.unit_id,
                                       "choice_code": "paid"})
                queued = battle.pending_chain.queued_action
                option = next(item.to_public_dict() for item
                              in battle.pending_chain.options_by_unit[actor.unit_id]
                              if item.action_code == "goblin_dismiss")
                if route == "standard":
                    candidates = build_reaction_candidates(
                        battle, actor, queued, option, difficulty_profile("standard"))
                    self.assertTrue(candidates)
                    payload = max(candidates, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_reaction(battle, actor, [option], "simple")
                else:
                    payload = tendency_reaction(battle, actor, [option], "tendency")
                self.assertEqual(payload["action_code"], "goblin_dismiss")
                battle.perform_action(payload)
                self.settle(battle)
                self.assertEqual(actor.current_hp, 1)

    def test_beg_reacts_to_enemy_cast_in_range_and_moves_in_enemy_turn(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=2):
            battle = create_battle(["excel_r276", "elite_soldier"], ["excel_r315"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r276")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = (
            Position(3, 3), Position(6, 4), Position(4, 3))
        battle.configure_turn_order([enemy.unit_id, actor.unit_id, ally.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "special_new_energy",
                               "target_unit_id": enemy.unit_id})
        self.assertIn("goblin_beg", [option.action_code for option in
                      battle.pending_chain.options_by_unit[actor.unit_id]])
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "goblin_beg"})
        prompt = battle.pending_damage_choice
        self.assertEqual(prompt["kind"], "optional_placement")
        selected = object_owned_optional_choice(battle, actor, prompt)
        self.assertIn(selected, prompt["options"])
        start = actor.position
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": selected})
        self.settle(battle)
        self.assertEqual(battle.active_player, 2)
        self.assertNotEqual(actor.position, start)
        self.assertEqual(actor.normal_move_actions_used, 0)


if __name__ == "__main__":
    unittest.main()
