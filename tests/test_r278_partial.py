"""R278 已确认的烟雾、净魂、闪烁突袭与潜伏规则。"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position, Skill
from wujiang.tactical.heroes.invisible_assassin import AssassinSmokeField
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R278ConfirmedBlinkRules(unittest.TestCase):
    class ProbeSkill(Skill):
        def execute(self, battle, actor, payload):
            return None

    def board(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r278", "excel_r031")
        actor = next(unit for unit in battle.player_units(1) if not unit.is_summon)
        enemy = next(unit for unit in battle.player_units(2) if not unit.is_summon)
        actor.position, enemy.position = Position(2, 2), Position(5, 2)
        enemy.max_health = enemy.current_hp = 12
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(12):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("闪烁突袭的后续攻击没有在12次连锁内结束")

    def test_public_kit_and_player_preview_pairs_target_and_cell(self):
        actor = create_hero("excel_r278", 1)
        self.assertEqual([skill.code for skill in actor.skills],
                         ["invisible_smoke", "assassin_soul_cleanse",
                          "invisible_blink_assault", "invisible_ultimate"])
        self.assertTrue(any(entry["code"] == "excel_r278" for entry in list_heroes()))
        battle, actor, enemy = self.board()
        skill = actor.get_skill("invisible_blink_assault")
        preview = skill.preview(battle, actor)
        self.assertEqual(preview["selection"]["mode"], "unit_cell")
        chosen = next(item for item in preview["selection"]["candidates"]
                      if item["id"] == enemy.unit_id)
        self.assertTrue(chosen["cells"])
        cell = chosen["cells"][0]
        self.assertTrue(skill.can_use(battle, actor, {"target_unit_id": enemy.unit_id, **cell})[0])

    def test_three_ai_routes_offer_legal_blink_payloads(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("invisible_blink_assault")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_soul_enemy_branch_breaks_shield_then_slows_without_damage(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("assassin_soul_cleanse")
        enemy.shields = 1
        before_hp, before_mana = enemy.current_hp, actor.current_mana
        self.assertIn(enemy.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertEqual(before_mana - 0.5, actor.current_mana)
        self.assertEqual(before_hp, enemy.current_hp)
        self.assertEqual(0, enemy.total_shields())
        self.assertEqual(1, enemy.stat("speed"))
        self.assertTrue(enemy.has_status("净魂减速"))

    def test_soul_magic_immunity_blocks_before_shield_and_dodge_after_shield(self):
        for magic_immune in (True, False):
            with self.subTest(magic_immune=magic_immune):
                battle, actor, enemy = self.board()
                skill = actor.get_skill("assassin_soul_cleanse")
                old_speed = enemy.stat("speed")
                enemy.shields = 1
                enemy.dodge_charges = 1
                enemy.magic_immunity = magic_immune
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": skill.code,
                                       "target_unit_id": enemy.unit_id})
                self.settle(battle)
                self.assertEqual(old_speed, enemy.stat("speed"))
                self.assertFalse(enemy.has_status("净魂减速"))
                self.assertEqual(1 if magic_immune else 0, enemy.total_shields())
                self.assertEqual(1 if magic_immune else 0, enemy.dodge_charges)

    def test_soul_player_target_and_three_ai_routes(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("assassin_soul_cleanse")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertEqual({actor.unit_id, enemy.unit_id}, set(action["preview"]["target_unit_ids"]))
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(enemy.unit_id, payload["target_unit_id"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        self.assertIn(actor.unit_id, action["preview"]["target_unit_ids"])

    def test_soul_slow_expires_after_two_real_target_turns(self):
        battle, actor, enemy = self.board()
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        base_speed = enemy.stat("speed")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "assassin_soul_cleanse",
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertEqual(1, enemy.stat("speed"))
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(1, enemy.stat("speed"))
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(enemy.has_status("净魂减速"))
        self.assertEqual(base_speed, enemy.stat("speed"))

    def test_soul_ai_skips_immune_or_already_slow_enemy(self):
        for immune in (True, False):
            with self.subTest(immune=immune):
                battle, actor, enemy = self.board()
                enemy.magic_immunity = immune
                if not immune:
                    enemy.base_stats.speed = 1
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "assassin_soul_cleanse")
                self.assertFalse(build_skill_candidates(
                    battle, actor, action, difficulty_profile("standard"),
                    instant_only=False))
                self.assertIsNone(simple_skill(battle, actor, action))
                self.assertIsNone(tendency_skill(battle, actor, action))

    def test_formal_enemy_blink_queues_two_separate_attack_hits(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("invisible_blink_assault")
        landing = next(cell for target, cells in skill.candidates(battle, actor)
                       if target is enemy for cell in cells if cell == Position(4, 2))
        before = enemy.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": enemy.unit_id,
                               "x": landing.x, "y": landing.y})
        self.settle(battle)
        self.assertEqual(actor.position, landing)
        self.assertLess(enemy.current_hp, before)
        self.assertEqual(sum(f"{enemy.name} 受到" in line and "点伤害" in line
                             for line in battle.logs), 2)
        self.assertEqual(sum(f"{enemy.name} 放弃了连锁" in line for line in battle.logs), 2)

    def test_no_attack_turn_grants_stealth_and_movement_lock_removes_blink(self):
        battle, actor, _ = self.board()
        actor.cannot_move = True
        skill = actor.get_skill("invisible_blink_assault")
        self.assertFalse(skill.can_use(battle, actor)[0])
        self.assertFalse(skill.preview(battle, actor)["cells"])
        battle.perform_action({"type": "end_turn"})
        self.assertTrue(actor.has_status("隐身"))

    def test_attacking_turn_does_not_grant_stealth(self):
        battle, actor, enemy = self.board()
        enemy.position = Position(3, 2)
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(actor.has_status("隐身"))

    def test_smoke_player_area_and_three_ai_candidates(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("invisible_smoke")
        preview = skill.preview(battle, actor)
        self.assertTrue(preview["cells"])
        self.assertTrue(preview["requires_target"])
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
            self.assertEqual(len(skill.chosen_cells(battle, actor, payload)), 9)

    def test_smoke_field_tracks_entry_exit_and_only_blocks_enemy_active_skills(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("invisible_smoke")
        cells = next(pattern for pattern in skill.patterns(battle, actor)
                     if enemy.position in pattern and actor.position not in pattern)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [{"x": cell.x, "y": cell.y} for cell in cells]})
        self.settle(battle)
        field = next(effect for effect in battle.field_effects
                     if isinstance(effect, AssassinSmokeField))
        self.assertEqual(field.board_marker(battle), "烟")
        self.assertEqual(set(field.affected_cells(battle)), set(cells))
        probe = self.ProbeSkill("smoke_active_probe", "主动技能探针", "", target_mode="self")
        passive = self.ProbeSkill("smoke_passive_probe", "被动技能探针", "", timing="passive")
        self.assertTrue(field.blocks_skill_use(battle, enemy, probe)[0])
        self.assertFalse(field.blocks_skill_use(battle, enemy, passive)[0])
        self.assertFalse(field.blocks_skill_use(battle, actor, probe)[0])
        enemy.magic_immunity = True
        self.assertFalse(field.blocks_skill_use(battle, enemy, probe)[0])
        enemy.magic_immunity = False
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(battle.active_turn_unit_id, enemy.unit_id)
        allowed, reason = enemy.get_skill("natsume_wind_word").can_use(battle, enemy)
        self.assertFalse(allowed)
        self.assertIn("烟雾", reason)
        enemy.position = Position(7, 7)
        self.assertFalse(field.blocks_skill_use(battle, enemy, probe)[0])
        allowed, reason = enemy.get_skill("natsume_wind_word").can_use(battle, enemy)
        self.assertTrue(allowed, reason)
        enemy.position = cells[0]
        self.assertTrue(field.blocks_skill_use(battle, enemy, probe)[0])
        battle.round_number = field.expires_round
        field.on_turn_start(battle, enemy)
        self.assertNotIn(field, battle.field_effects)

    def test_smoke_attack_rolls_once_and_scoring_uses_expectation(self):
        battle, actor, enemy = self.board()
        field = AssassinSmokeField(actor.player_id, [enemy.position], battle.round_number + 2)
        battle.add_field_effect(field)
        payload = {"type": "attack", "unit_id": enemy.unit_id}
        with mock.patch.object(battle, "roll_chance", return_value=False) as roll:
            self.assertFalse(battle.basic_attack_resolution_allowed(enemy, payload))
            self.assertFalse(battle.basic_attack_resolution_allowed(enemy, payload))
            roll.assert_called_once()
        self.assertEqual(payload["basic_attack_failed_reason"], "烟雾")
        ctx = DamageContext(source=enemy, target=actor, attack_power=3,
                            is_skill=False, action_name="普攻", tags={"attack"})
        with mock.patch("wujiang.tactical.heroes.invisible_assassin.direct_scoring", return_value=True):
            field.on_before_damage(battle, ctx)
            field.on_before_damage(battle, ctx)
        self.assertEqual(ctx.complete_block_chance, 0.5)

    def test_smoke_formal_basic_attack_miss_is_public_and_does_not_hurt(self):
        battle, actor, enemy = self.board()
        actor.position = Position(4, 2)
        battle.add_field_effect(AssassinSmokeField(actor.player_id, [enemy.position],
                                                   battle.round_number + 2))
        actor.attacks_used = 1  # End this fixture turn without triggering the separate stealth trait.
        battle.perform_action({"type": "end_turn"})
        before = actor.current_hp
        with mock.patch.object(battle, "roll_chance", return_value=False) as roll:
            battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                                   "target_unit_id": actor.unit_id})
            self.settle(battle)
            roll.assert_called_once()
        self.assertEqual(actor.current_hp, before)
        self.assertTrue(any("烟雾普攻判定：落空" in line for line in battle.logs))

    def cast_smoke_on_enemy(self, battle, actor, enemy):
        skill = actor.get_skill("invisible_smoke")
        cells = next(pattern for pattern in skill.patterns(battle, actor)
                     if enemy.position in pattern and actor.position not in pattern)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [{"x": cell.x, "y": cell.y} for cell in cells]})
        return next(effect for effect in battle.field_effects
                    if isinstance(effect, AssassinSmokeField))

    def test_smoke_pierces_shield_after_independent_chain_window(self):
        battle, actor, enemy = self.board()
        enemy.shields = 2
        field = self.cast_smoke_on_enemy(battle, actor, enemy)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.queued_action.action_type, "skill_effect")
        self.assertFalse(field.contains_enemy(battle, enemy))
        self.assertEqual(enemy.total_shields(), 2)
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 1)
        self.assertTrue(field.contains_enemy(battle, enemy))
        self.assertTrue(any("护盾被【烟雾】贯穿" in line for line in battle.logs))

    def test_smoke_reentry_queues_a_new_chain_and_rechecks_location(self):
        battle, actor, enemy = self.board()
        field = self.cast_smoke_on_enemy(battle, actor, enemy)
        self.settle(battle)
        self.assertTrue(field.contains_enemy(battle, enemy))
        battle.move_unit(enemy, Position(7, 7), via_skill=True, allow_anywhere=True)
        self.assertFalse(field.contains_enemy(battle, enemy))
        enemy.shields = 1
        battle.move_unit(enemy, Position(5, 2), via_skill=True, allow_anywhere=True)
        self.assertIsNotNone(battle.pending_chain)
        self.assertFalse(field.contains_enemy(battle, enemy))
        battle.move_unit(enemy, Position(7, 7), via_skill=True, allow_anywhere=True)
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 1)
        battle.move_unit(enemy, Position(5, 2), via_skill=True, allow_anywhere=True)
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 0)
        self.assertTrue(field.contains_enemy(battle, enemy))

    def test_smoke_old_entry_cannot_hit_after_exit_and_reentry_in_same_chain(self):
        battle, actor, enemy = self.board()
        enemy.shields = 2
        field = self.cast_smoke_on_enemy(battle, actor, enemy)
        self.assertIsNotNone(battle.pending_chain)
        battle.move_unit(enemy, Position(7, 7), via_skill=True, allow_anywhere=True)
        battle.move_unit(enemy, Position(5, 2), via_skill=True, allow_anywhere=True)
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 1)
        self.assertTrue(field.contains_enemy(battle, enemy))
        self.assertEqual(sum("护盾被【烟雾】贯穿" in line for line in battle.logs), 1)

    def test_smoke_magic_immunity_and_dodge_resist_current_entry(self):
        battle, actor, enemy = self.board()
        enemy.magic_immunity = True
        enemy.shields = 1
        field = self.cast_smoke_on_enemy(battle, actor, enemy)
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 1)
        self.assertFalse(field.contains_enemy(battle, enemy))
        enemy.magic_immunity = False
        battle.move_unit(enemy, Position(7, 7), via_skill=True, allow_anywhere=True)
        enemy.dodge_charges = 1
        battle.move_unit(enemy, Position(5, 2), via_skill=True, allow_anywhere=True)
        self.settle(battle)
        self.assertEqual(enemy.dodge_charges, 0, battle.logs[-20:])
        self.assertEqual(enemy.total_shields(), 0)
        self.assertFalse(field.contains_enemy(battle, enemy))
        battle.move_unit(enemy, Position(7, 7), via_skill=True, allow_anywhere=True)
        enemy.shields = 1
        battle.move_unit(enemy, Position(5, 2), via_skill=True, allow_anywhere=True)
        self.settle(battle)
        self.assertEqual(enemy.total_shields(), 0)
        self.assertTrue(field.contains_enemy(battle, enemy))


if __name__ == "__main__":
    unittest.main()
