"""Focused R274 Origin reaction and the unaffected-skill chain boundary."""

import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.rooms.ai import choose_chain_reaction as standard_reaction
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_reaction
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_reaction
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice


class R274ConfirmedOrigin(unittest.TestCase):
    @staticmethod
    def ring_board(*, extra_enemy=False):
        battle = create_battle(["excel_r274"], ["elite_soldier"] * (2 if extra_enemy else 1))
        actor = next(iter(battle.player_units(1)))
        enemies = list(battle.player_units(2))
        actor.position = Position(2, 4)
        enemies[0].position = Position(4, 4)
        if extra_enemy:
            enemies[1].position = Position(5, 4)
        battle.configure_turn_order([actor.unit_id, *(enemy.unit_id for enemy in enemies)])
        battle.start_current_turn()
        return battle, actor, enemies

    @staticmethod
    def finish_chain(battle):
        for _ in range(12):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip",
                                   "unit_id": battle.pending_chain.current_unit_id()})
        raise AssertionError("圆环连锁没有在预期内结束")

    @staticmethod
    def board(*, points=1, hupa=True):
        left = ["excel_r274"] if hupa else ["elite_soldier"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=2):
            battle = create_battle(left, ["elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(4, 2)
        actor.gain_mana_points(points)
        battle.configure_turn_order([enemy.unit_id, actor.unit_id])
        battle.start_current_turn()
        return battle, actor, enemy

    def test_public_exact_confirmed_kit(self):
        actor = create_hero("excel_r274", 1)
        self.assertEqual((9, 1, 5, 3, 1, 5), (actor.level, *(actor.stat(name) for name in
                         ("attack", "defense", "speed", "attack_range", "mana"))))
        self.assertEqual({"hupa_origin", "hupa_ring", "hupa_satan", "hupa_satan_cannon", "hupa_giant_evil", "knockback", "pierce"},
                         set(actor.skill_map()))
        self.assertTrue(any(item["code"] == "excel_r274" for item in list_heroes()))
        self.assertIn("胡帕轮初献祭", {trait.name for trait in actor.traits})
        self.assertIn("胡帕攻击回复", {trait.name for trait in actor.traits})

    @staticmethod
    def sacrifice_board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r274", "elite_soldier", "elite_soldier"],
                                   ["elite_soldier"])
        hupa = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r274")
        allies = [unit for unit in battle.player_units(1) if unit is not hupa]
        return battle, hupa, allies

    def test_first_turn_sacrifice_and_same_name_gate(self):
        battle, hupa, allies = self.sacrifice_board()
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual("optional_unit_selection", prompt["kind"])
        self.assertEqual(hupa.unit_id, prompt["unit_id"])
        self.assertEqual(1, len(prompt["options"]))
        victim = battle.units[prompt["options"][0]]
        other = next(unit for unit in allies if unit is not victim)
        hupa.current_mana = 3
        battle.perform_action({"type": "damage_choice", "unit_id": hupa.unit_id,
                               "target_unit_id": victim.unit_id})
        self.assertFalse(victim.alive)
        self.assertIn(victim, battle.destroyed_units)
        self.assertEqual(1, hupa.mana_points)
        self.assertEqual(4, hupa.current_mana)
        self.assertIn(victim.name, next(trait for trait in hupa.traits
                                        if trait.name == "胡帕轮初献祭").sacrificed_names)
        other.position = Position(hupa.position.x, hupa.position.y - 1)
        trait = next(trait for trait in hupa.traits if trait.name == "胡帕轮初献祭")
        self.assertEqual([], trait.candidates(battle))
        other.name = "不同名友军"
        self.assertEqual([other], trait.candidates(battle))

    def test_sacrificing_active_ally_advances_turn(self):
        battle, hupa, _ = self.sacrifice_board()
        victim = battle.units[battle.pending_damage_choice["options"][0]]
        enemy = next(iter(battle.player_units(2)))
        battle.configure_turn_order([victim.unit_id, hupa.unit_id, enemy.unit_id])
        battle.perform_action({"type": "damage_choice", "unit_id": hupa.unit_id,
                               "target_unit_id": victim.unit_id})
        self.assertFalse(victim.alive)
        self.assertIs(battle.current_turn_unit(), hupa)
        self.assertIsNone(battle.pending_damage_choice)

    def test_sacrifice_ai_declines_healthy_hero_but_accepts_cheap_summon(self):
        battle, hupa, _ = self.sacrifice_board()
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        victim = battle.units[prompt["options"][0]]
        for choose in (standard_choice, simple_choice, tendency_choice):
            self.assertEqual("decline", choose(battle)["target_unit_id"])
        victim.is_summon = True
        victim.level = 1
        victim.current_hp = 0.25
        for choose in (standard_choice, simple_choice, tendency_choice):
            self.assertEqual(victim.unit_id, choose(battle)["target_unit_id"])
        self.assertTrue(victim.alive)

    def test_sacrifice_offered_at_enemy_hero_turn_start(self):
        battle, hupa, _ = self.sacrifice_board()
        battle.perform_action({"type": "damage_choice", "unit_id": hupa.unit_id,
                               "target_unit_id": "decline"})
        enemy = next(iter(battle.player_units(2)))
        for _ in range(8):
            battle.perform_action({"type": "end_turn"})
            prompt = battle.pending_damage_choice
            if prompt is None:
                continue
            self.assertEqual(hupa.unit_id, prompt["unit_id"])
            if prompt["choice_context"]["turn_unit_id"] == enemy.unit_id:
                self.assertEqual("optional_unit_selection", prompt["kind"])
                return
            battle.perform_action({"type": "damage_choice", "unit_id": hupa.unit_id,
                                   "target_unit_id": "decline"})
        self.fail("敌方武将回合开始时没有给胡帕轮初献祭选择")

    def test_origin_cancels_enemy_self_buff_and_preserves_paid_use(self):
        battle, actor, enemy = self.board()
        mana_before = enemy.current_mana
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "shensu"})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(["hupa_origin"], [option.action_code for option in
                         battle.pending_chain.options_by_unit[actor.unit_id]])
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "hupa_origin"})
        self.assertIsNone(battle.pending_chain)
        self.assertEqual(0, actor.mana_points)
        self.assertEqual(mana_before - 1, enemy.current_mana)
        self.assertEqual(1, enemy.get_skill("shensu").uses_this_turn)
        self.assertFalse(any(status.name == "神速" for status in enemy.statuses))
        self.assertTrue(any("因【原力】失败" in line for line in battle.logs))
        self.assertFalse(any(status.name == "原力无效" for status in enemy.statuses))
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "headshot"})
        self.assertIsNone(battle.pending_chain)
        self.assertTrue(any(status.name == "爆头姿态" for status in enemy.statuses))

    def test_no_point_or_no_global_reactor_keeps_old_window_behavior(self):
        for points, hupa in ((0, True), (1, False)):
            battle, _, enemy = self.board(points=points, hupa=hupa)
            battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                                   "skill_code": "headshot"})
            self.assertIsNone(battle.pending_chain)
            self.assertTrue(any(status.name == "爆头姿态" for status in enemy.statuses))

    def test_origin_does_not_offer_for_enemy_attack_or_friendly_skill(self):
        battle, actor, enemy = self.board()
        origin = actor.get_skill("hupa_origin")
        attack = battle.build_queued_action({"type": "attack", "unit_id": enemy.unit_id,
                                             "target_unit_id": actor.unit_id})
        self.assertFalse(origin.can_react_to(battle, actor, attack)[0])
        enemy_skill = battle.build_queued_action({"type": "skill", "unit_id": enemy.unit_id,
                                                  "skill_code": "headshot"})
        friendly = replace(enemy_skill, actor_id=actor.unit_id,
                           source_player_id=actor.player_id)
        self.assertFalse(origin.can_react_to(battle, actor, friendly)[0])

    def test_three_ai_routes_choose_origin_for_enemy_limited_buff(self):
        battle, actor, enemy = self.board()
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "headshot"})
        options = [option.to_public_dict() for option in
                   battle.pending_chain.options_by_unit[actor.unit_id]]
        for chooser, difficulty in ((standard_reaction, "standard"),
                                    (simple_reaction, "simple"),
                                    (tendency_reaction, "tendency")):
            payload = chooser(battle, actor, options, difficulty)
            self.assertIsNotNone(payload)
            self.assertEqual("hupa_origin", payload["action_code"])
            self.assertTrue(actor.get_skill("hupa_origin").can_react_with_payload(
                battle, actor, battle.pending_chain.queued_action, payload)[0])

    def test_ring_teleports_over_blocker_without_revealing_caster(self):
        battle, actor, enemies = self.ring_board(extra_enemy=True)
        target, blocker = enemies
        actor.add_status(InvincibleUntilActionStatus(), source=actor)
        target.add_status(InvincibleUntilActionStatus(), source=target)
        ring = actor.get_skill("hupa_ring")
        preview = ring.preview(battle, actor)
        self.assertEqual("unit_direction", preview["selection"]["mode"])
        self.assertIn(target.unit_id, preview["target_unit_ids"])
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": "hupa_ring", "target_unit_id": target.unit_id,
                   "direction": {"dx": 1, "dy": 0}}
        self.assertTrue(ring.can_use(battle, actor, payload)[0])
        battle.perform_action(payload)
        self.finish_chain(battle)
        self.assertEqual(Position(9, 4), target.position)
        self.assertEqual(Position(5, 4), blocker.position)
        self.assertTrue(actor.is_stealthed())
        self.assertEqual(1, ring.uses_this_battle)

    def test_ring_uses_farthest_legal_endpoint_and_pierces_shield(self):
        battle, actor, enemies = self.ring_board()
        target = enemies[0]
        target.position = Position(battle.width - 3, 4)
        target.shields = 1
        ring = actor.get_skill("hupa_ring")
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": "hupa_ring", "target_unit_id": target.unit_id,
                   "direction": {"dx": 1, "dy": 0}}
        battle.perform_action(payload)
        self.finish_chain(battle)
        self.assertEqual(Position(battle.width - 1, 4), target.position)
        self.assertEqual(0, target.total_shields())
        self.assertTrue(any("护盾被【胡帕的圆环】贯穿" in line for line in battle.logs))
        self.assertGreater(ring.cooldown_remaining, 0)

    def test_ring_does_not_move_magic_immune_target(self):
        battle, actor, enemies = self.ring_board()
        target = enemies[0]
        target.magic_immunity = True
        target.shields = 1
        ring = actor.get_skill("hupa_ring")
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": "hupa_ring", "target_unit_id": target.unit_id,
                   "direction": {"dx": 1, "dy": 0}}
        self.assertLess(ring.ai_payload_value(battle, actor, payload), 0)
        battle.perform_action(payload)
        self.finish_chain(battle)
        self.assertEqual(Position(4, 4), target.position)
        self.assertEqual(1, target.total_shields())

    def test_ring_piercing_consumes_shield_before_dodge_but_does_not_move(self):
        battle, actor, enemies = self.ring_board()
        target = enemies[0]
        target.shields = 1
        target.dodge_charges = 1
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hupa_ring", "target_unit_id": target.unit_id,
                               "direction": {"dx": 1, "dy": 0}})
        self.finish_chain(battle)
        self.assertEqual(Position(4, 4), target.position)
        self.assertEqual(0, target.total_shields())
        self.assertEqual(0, target.dodge_charges)
        self.assertTrue(any("闪避了【胡帕的圆环】" in line for line in battle.logs))

    def test_ring_ai_candidates_use_real_direction_and_destination(self):
        battle, actor, enemies = self.ring_board()
        ring = actor.get_skill("hupa_ring")
        candidates = ring.ai_payload_candidates(battle, actor, {})
        self.assertEqual(8 * len(ring.targets(battle, actor)), len(candidates))
        self.assertTrue(all(ring.can_use(battle, actor, candidate)[0] for candidate in candidates))
        self.assertEqual(-1000.0, ring.ai_payload_value(battle, actor, {
            "target_unit_id": enemies[0].unit_id,
            "direction": {"dx": -1, "dy": 0}}))

    def test_ring_three_ai_routes_offer_legal_profitable_direction(self):
        battle, actor, enemies = self.ring_board()
        skill = actor.get_skill("hupa_ring")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        choices = [max(standard, key=lambda item: item.score).payload if standard else None,
                   simple_skill(battle, actor, action), tendency_skill(battle, actor, action)]
        for payload in choices:
            self.assertIsNotNone(payload)
            self.assertEqual(enemies[0].unit_id, payload["target_unit_id"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
            self.assertGreater(skill.ai_payload_value(battle, actor, payload), 0)


if __name__ == "__main__":
    unittest.main()
