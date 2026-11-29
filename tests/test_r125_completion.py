"""R125 source answer and formal action checks."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice


class R125Completion(unittest.TestCase):
    def board(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r125", "elite_soldier"],
                                   ["elite_soldier", "excel_r031"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r125")
        friend = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemies = list(battle.player_units(2))
        actor.position, friend.position = Position(3, 3), Position(5, 5)
        enemies[0].position, enemies[1].position = Position(6, 6), Position(7, 7)
        battle.configure_turn_order([actor.unit_id, friend.unit_id]
                                    + [unit.unit_id for unit in enemies])
        battle.start_current_turn()
        friend.alive = False
        battle.cleanup_dead_units()
        return battle, actor, friend, enemies

    def settle(self, battle, *, inherit_choice=None):
        for _ in range(16):
            if battle.pending_chain is not None:
                battle.perform_action({"type": "chain_skip"})
            elif battle.pending_damage_choice is not None:
                prompt = battle.pending_damage_choice
                self.assertEqual(prompt["kind"], "required_option_selection")
                choice = inherit_choice or prompt["options"][0]
                self.assertIn(choice, prompt["options"])
                battle.perform_action({"type": "damage_choice", "unit_id": prompt["unit_id"],
                                       "target_unit_id": choice})
            else:
                return
        self.fail("灵媒术选择或连锁没有完成")

    def test_kit_and_preview_uses_original_dead_body(self):
        battle, actor, friend, _ = self.board()
        skill = actor.get_skill("spirit_medium")
        self.assertIsNotNone(skill)
        self.assertIn(friend.unit_id, [item["id"] for item in skill.preview(battle, actor)["selection"]["candidates"]])
        self.assertEqual(skill.preview(battle, actor)["selection"]["mode"], "revive_unit_cell")

    def test_formal_revival_pays_current_half_hp_and_inherits_one_stat(self):
        battle, actor, friend, _ = self.board()
        skill = actor.get_skill("spirit_medium")
        actor.current_hp = 7
        cell = skill.landings(battle, actor, friend)[0]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "revive_unit_id": friend.unit_id,
                               "x": cell.x, "y": cell.y})
        self.settle(battle)
        self.assertEqual(actor.current_hp, 3.5)
        self.assertIs(battle.units[friend.unit_id], friend)
        self.assertTrue(friend.alive)
        self.assertEqual(friend.current_hp, friend.max_health)
        self.assertEqual(friend.position, cell)
        self.assertTrue(friend.has_status("灵媒活动范围"))
        self.assertEqual(skill.uses_this_turn, 1)
        self.assertEqual(actor.stat("attack"), friend.stat("attack"))

    def test_enemy_original_changes_control_and_copied_skill_has_own_counter(self):
        battle, actor, _, enemies = self.board()
        target = enemies[1]
        original_player = target.player_id
        original_slot = battle.unit_turn_slot_id(target)
        target.alive = False
        battle.cleanup_dead_units()
        skill = actor.get_skill("spirit_medium")
        cell = skill.landings(battle, actor, target)[0]
        inherited = target.get_skill("natsume_wind_word")
        inherited.uses_this_battle = 1
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "revive_unit_id": target.unit_id,
                               "x": cell.x, "y": cell.y})
        self.settle(battle, inherit_choice=f"{target.unit_id}:skill:{inherited.code}")
        self.assertIs(battle.units[target.unit_id], target)
        self.assertNotEqual(target.player_id, original_player)
        self.assertEqual(target.player_id, actor.player_id)
        self.assertEqual(battle.unit_turn_slot_id(target), original_slot)
        copied = actor.get_skill(inherited.code)
        self.assertIsNotNone(copied)
        self.assertIsNot(copied, inherited)
        self.assertEqual(copied.uses_this_battle, 0)
        self.assertEqual(inherited.uses_this_battle, 1)

    def test_inherited_trait_and_stat_are_distinct_one_choice_options(self):
        battle, actor, friend, _ = self.board()
        options = actor.get_skill("spirit_medium").inheritance_options(battle, friend)
        self.assertIn(f"{friend.unit_id}:stat:attack", options)
        self.assertIn(f"{friend.unit_id}:skill:machine_gun", options)
        self.assertIn(f"{friend.unit_id}:trait:0", options)
        self.assertEqual(options[f"{friend.unit_id}:stat:attack"][2], ("stat", "attack"))

    def test_three_ai_routes_offer_legal_graveyard_candidates(self):
        battle, actor, friend, _ = self.board()
        skill = actor.get_skill("spirit_medium")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["revive_unit_id"], friend.unit_id)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_three_ai_routes_formally_recover_the_body(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, friend, _ = self.board()
                skill = actor.get_skill("spirit_medium")
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == skill.code)
                payload = (max(build_skill_candidates(
                    battle, actor, action, difficulty_profile("standard"),
                    instant_only=False), key=lambda item: item.score).payload
                    if route == "standard" else
                    simple_skill(battle, actor, action) if route == "simple" else
                    tendency_skill(battle, actor, action))
                battle.perform_action(payload)
                chooser = {"standard": standard_choice,
                           "simple": simple_choice,
                           "tendency": tendency_choice}[route]
                while battle.pending_chain is not None:
                    battle.perform_action({"type": "chain_skip"})
                self.assertIsNotNone(battle.pending_damage_choice)
                ai_choice = chooser(battle)
                self.assertIn(ai_choice["target_unit_id"],
                              battle.pending_damage_choice["options"])
                battle.perform_action(ai_choice)
                self.settle(battle)
                self.assertTrue(friend.alive)
                self.assertIs(battle.units[friend.unit_id], friend)
                self.assertTrue(any("继承" in line for line in battle.logs))

    def test_hidden_occupant_does_not_disclose_placement_in_preview(self):
        battle, actor, friend, enemies = self.board()
        skill = actor.get_skill("spirit_medium")
        cell = skill.landings(battle, actor, friend)[0]
        hidden = enemies[0]
        hidden.position = cell
        hidden.add_status(InvincibleUntilActionStatus(), source=hidden)
        self.assertFalse(battle.unit_can_be_selected(hidden, actor=actor)[0])
        visible = skill.preview(battle, actor)["selection"]["candidates"]
        self.assertIn({"x": cell.x, "y": cell.y}, visible[0]["cells"])
        self.assertNotIn(cell, skill.landings(battle, actor, friend, observer_view=False))

    def test_recalled_body_dies_when_leaving_nine_by_nine(self):
        battle, actor, friend, _ = self.board()
        skill = actor.get_skill("spirit_medium")
        cell = Position(4, 3)
        self.assertIn(cell, skill.landings(battle, actor, friend))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "revive_unit_id": friend.unit_id,
                               "x": cell.x, "y": cell.y})
        self.settle(battle)
        battle.move_unit(friend, Position(7, 3), via_skill=True, allow_anywhere=True)
        self.assertTrue(friend.alive)
        battle.move_unit(actor, Position(0, 0), via_skill=True, allow_anywhere=True)
        self.assertFalse(friend.alive)


if __name__ == "__main__":
    unittest.main()
