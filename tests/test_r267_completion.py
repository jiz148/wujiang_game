"""R267 source and answered-rule coverage before public roster acceptance."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import RoomBattleEntry, create_battle, create_hero, create_room_battle
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.multiplayer import GameRoom, battle_state_for_viewer
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R267CompletionRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r267", "elite_soldier"], ["excel_r031"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r267")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(9, 9), Position(4, 3)
        actor.max_health = actor.current_hp = 20
        ally.max_health = ally.current_hp = 20
        enemy.max_health = enemy.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_free_flyover_then_paid_use(self):
        battle, actor, _, enemy = self.board()
        enemy.position = Position(9, 8)
        skill = actor.get_skill("fly_leap")
        initial = actor.current_mana
        self.assertEqual(0, skill.mana_cost_for_payload(battle, actor))
        first = next({"type": "skill", "unit_id": actor.unit_id,
                      "skill_code": skill.code, "x": cell["x"], "y": cell["y"]}
                     for cell in skill.preview(battle, actor)["cells"])
        battle.perform_action(first)
        self.settle(battle)
        self.assertEqual(initial, actor.current_mana)
        self.assertEqual(1, skill.mana_cost_for_payload(battle, actor))
        second = next({"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": skill.code, "x": cell["x"], "y": cell["y"]}
                      for cell in skill.preview(battle, actor)["cells"])
        battle.perform_action(second)
        self.settle(battle)
        self.assertEqual(initial - 1, actor.current_mana)
        self.assertFalse(skill.can_use(battle, actor)[0])

    def test_sword_tied_highest_stat_and_growth(self):
        battle, actor, _, enemy = self.board()
        enemy.base_stats.attack = enemy.base_stats.defense = 4
        enemy.base_stats.speed = enemy.base_stats.attack_range = 1
        skill = actor.get_skill("skeleton_evil_sword")
        preview = skill.preview(battle, actor)
        options = preview["selection"]["options_by_target"][enemy.unit_id]
        self.assertEqual({"attack:attack", "attack:defense", "defense:attack", "defense:defense"},
                         {item["code"] for item in options})
        before = enemy.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                               "target_unit_id": enemy.unit_id, "option_code": "defense:attack"})
        self.settle(battle)
        self.assertLess(enemy.current_hp, before)
        self.assertEqual(3, enemy.stat("defense"))
        self.assertEqual(4, actor.stat("attack"))
        self.assertFalse(skill.can_use(battle, actor)[0])

    def test_sword_piercing_followup_after_shield_with_chain_window(self):
        battle, actor, _, enemy = self.board()
        enemy.shields = enemy.protection_shields = 2
        before = enemy.current_hp
        stat = actor.get_skill("skeleton_evil_sword").highest(enemy)[0]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "skeleton_evil_sword",
                               "target_unit_id": enemy.unit_id,
                               "option_code": f"{stat}:defense"})
        self.settle(battle)
        self.assertEqual(before, enemy.current_hp)
        self.assertEqual(0, enemy.protection_shields)
        self.assertEqual(getattr(enemy.base_stats, stat) - 1, enemy.stat(stat))
        self.assertEqual(actor.base_stats.defense + 1, actor.stat("defense"))
        self.assertTrue(any("邪恶短剑破魔附效" in line and "连锁" in line for line in battle.logs))

    def test_sword_magic_immunity_blocks_damage_and_followup(self):
        battle, actor, _, enemy = self.board()
        enemy.magic_immunity = True
        before = enemy.current_hp
        stat = actor.get_skill("skeleton_evil_sword").highest(enemy)[0]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "skeleton_evil_sword",
                               "target_unit_id": enemy.unit_id,
                               "option_code": f"{stat}:defense"})
        self.settle(battle)
        self.assertEqual(before, enemy.current_hp)
        self.assertIsNone(enemy.get_status("邪恶短剑削弱"))
        self.assertIsNone(actor.get_status("邪恶短剑成长"))

    def test_bone_punch_damage_then_fill_and_clip(self):
        battle, actor, _, enemy = self.board()
        enemy.position = Position(1, 2)
        skill = actor.get_skill("skeleton_bone_punch")
        pattern = next(pattern for pattern in skill.patterns(battle, actor)
                       if Position(1, 2) in pattern and Position(0, 0) in pattern)
        before = enemy.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                               "cells": [{"x": cell.x, "y": cell.y} for cell in pattern]})
        self.settle(battle)
        self.assertLess(enemy.current_hp, before)
        self.assertTrue(any(unit.hero_code == "cemetery_plain_bone" for unit in battle.player_units(1)))
        self.assertFalse(skill.can_use(battle, actor)[0])

    def test_death_bone_keeps_slot_then_third_own_turn_returns(self):
        battle, actor, _, enemy = self.board()
        actor.alive = False
        actor.current_hp = 0
        battle.cleanup_dead_units()
        bone = next(unit for unit in battle.player_units(1)
                    if unit.hero_code == "skeleton_death_bone")
        self.assertEqual(bone.unit_id, battle.turn_order_unit_ids[0])
        self.assertEqual(Position(3, 3), bone.position)
        self.assertNotIn(actor.unit_id, battle.units)
        self.assertIsNone(battle.winner)
        battle._damage_choice_active = True
        battle._damage_choice_decisions = [bone.unit_id]
        for turn in range(3):
            battle.turn_slot_index = 0
            battle.active_turn_unit_id = bone.unit_id
            battle.start_current_turn()
            self.assertEqual(turn < 2, bone.unit_id in battle.units, f"turn={turn}")
        self.assertEqual(Position(3, 3), actor.position)
        self.assertEqual(actor.max_health, actor.current_hp)
        self.assertEqual(actor.max_mana(), actor.current_mana)
        self.assertEqual(actor.unit_id, battle.turn_order_unit_ids[0])

    def test_death_bone_real_turn_end_prompts_then_returns(self):
        battle, actor, _, _ = self.board()
        actor.owner_seat_id = 3
        room = GameRoom("B0NE01", seat_count=4)
        room.seats[2].team_id, room.seats[3].team_id = 2, 1
        room.battle = battle
        room.status = "battle"
        room.seats[3].set_ai()
        actor.alive = False
        actor.current_hp = 0
        battle.cleanup_dead_units()
        bone = next(unit for unit in battle.player_units(1)
                    if unit.hero_code == "skeleton_death_bone")
        for _ in range(9):
            battle.perform_action({"type": "end_turn"})
        prompt = battle.pending_damage_choice
        self.assertEqual("required_unit_selection", prompt["kind"])
        self.assertEqual([bone.unit_id], prompt["options"])
        self.assertEqual(3, prompt["owner_seat_id"])
        self.assertIs(room._current_prompt_seat(), room.seats[3])
        action, reason, reactor = room._next_ai_planned_action()
        self.assertEqual("ai_damage_choice", reason)
        self.assertIs(reactor, bone)
        self.assertEqual(bone.unit_id, action["target_unit_id"])
        battle.perform_action(action)
        self.assertIn(actor.unit_id, battle.units)
        self.assertEqual(actor.unit_id, battle.active_turn_unit_id)
        self.assertTrue(actor.turn_ready)

    def test_proud_knight_kill_leaves_death_bone_playable_in_bp_room(self):
        battle = create_room_battle([RoomBattleEntry("excel_r267", 1, 3)],
                                    [RoomBattleEntry("excel_r200", 2, 4)], mode="bp")
        actor = next(iter(battle.hero_units(1)))
        knight = next(iter(battle.hero_units(2)))
        horse = battle.mounted_unit_for(knight)
        knight.position = horse.position = Position(4, 4)
        actor.position = Position(5, 4)
        actor.current_hp = 0.25
        battle.configure_turn_order([knight.unit_id, actor.unit_id])
        battle.start_current_turn()
        room = GameRoom("B0NE02", mode="bp", seat_count=4)
        room.battle = battle
        room.status = "battle"
        room.seats[3].set_ai()
        room.seats[4].set_ai()

        battle.perform_action({"type": "skill", "unit_id": knight.unit_id, "skill_code": "pierce",
                               "cells": [Position(5, 4).to_dict(), Position(6, 4).to_dict()]})
        self.settle(battle)
        self.assertNotIn(actor.unit_id, battle.units)
        battle.perform_action({"type": "end_turn"})
        bone = battle.current_turn_unit()
        self.assertEqual("skeleton_death_bone", bone.hero_code)
        self.assertIs(room._current_prompt_seat(), room.seats[3])
        self.assertEqual([bone.unit_id], [unit["unit_id"] for unit in
                         battle_state_for_viewer(battle, 1, viewer_seat_id=3)["active_units"]])
        self.assertEqual([], battle_state_for_viewer(battle, 1, viewer_seat_id=1)["active_units"])
        action, reason, reactor = room._next_ai_planned_action()
        self.assertEqual("ai_turn", reason)
        self.assertIs(reactor, bone)
        battle.perform_action(action)

    def test_death_bone_destroyed_skips_original_turn_slot(self):
        battle, actor, _, _ = self.board()
        actor.alive = False
        actor.current_hp = 0
        battle.cleanup_dead_units()
        bone = next(unit for unit in battle.player_units(1)
                    if unit.hero_code == "skeleton_death_bone")
        bone.alive = False
        bone.current_hp = 0
        battle.cleanup_dead_units()
        self.assertEqual(actor.unit_id, battle.turn_order_unit_ids[0])
        self.assertNotIn(actor.unit_id, battle.units)

    def test_lone_death_bone_preserves_side_until_it_dies(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r267"], ["excel_r031"])
        actor = next(iter(battle.player_units(1)))
        actor.alive = False
        actor.current_hp = 0
        battle.cleanup_dead_units()
        bone = next(iter(battle.player_units(1)))
        self.assertEqual("skeleton_death_bone", bone.hero_code)
        self.assertIsNone(battle.winner)
        bone.alive = False
        bone.current_hp = 0
        battle.cleanup_dead_units()
        self.assertEqual(2, battle.winner)

    def test_three_ai_routes_supply_legal_sword_and_punch_choices(self):
        battle, actor, ally, enemy = self.board()
        enemy.base_stats.defense = 1
        for code in ("skeleton_evil_sword", "skeleton_bone_punch"):
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item.get("code") == code)
            standard = build_skill_candidates(battle, actor, action,
                                              difficulty_profile("standard"), instant_only=False)
            self.assertTrue(standard)
            for payload in (max(standard, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload)
                self.assertTrue(actor.get_skill(code).can_use(battle, actor, payload)[0])

    def test_soul_burst_ai_values_a_kill_after_free_burst_is_used(self):
        battle, actor, ally, enemy = self.board()
        ally.position = Position(9, 9)
        enemy.current_hp = 0.25
        actor.current_hp = 1
        free_burst = actor.get_skill("skeleton_explosion")
        soul = actor.get_skill("skeleton_soul_explosion")
        payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": soul.code}
        self.assertGreater(free_burst.ai_payload_value(battle, actor, payload),
                           soul.ai_payload_value(battle, actor, payload))
        free_burst.uses_this_turn = 1
        self.assertGreater(soul.ai_payload_value(battle, actor, payload), 18)
        actor.current_hp = 0.5
        self.assertLess(soul.ai_payload_value(battle, actor, payload), 0)


if __name__ == "__main__":
    unittest.main()
