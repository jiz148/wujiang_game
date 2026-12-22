"""R265 answered lotus and beast separation behavior."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, HealContext, Position
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R265Completion(unittest.TestCase):
    @staticmethod
    def board(with_leopard: bool = False):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r265"],
                                   ["excel_r061", "elite_soldier"] if with_leopard
                                   else ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.name == "豹头王。祖亚")
        actor.position = Position(3, 3)
        actor.max_health = actor.current_hp = 10
        enemy = next(unit for unit in battle.player_units(2) if unit.name == "精兵")
        enemy.position = Position(6, 3)
        if with_leopard:
            leopard = next(unit for unit in battle.player_units(2) if unit.name == "豹头人")
            leopard.position = Position(9, 9)
            return battle, actor, enemy, leopard
        return battle, actor, enemy

    @staticmethod
    def skill_action(battle, actor, code):
        return next(item for item in battle.action_snapshot_for(actor)["actions"]
                    if item.get("code") == code)

    def test_enemy_leopard_returns_to_caster_side_at_full_resources(self):
        battle, actor, _, leopard = self.board(True)
        leopard.current_hp = 0
        leopard.alive = False
        battle.cleanup_dead_units()
        skill = actor.get_skill("leopard_lotus")
        self.assertIn(leopard, skill.return_candidates(battle))
        preview = self.skill_action(battle, actor, skill.code)["preview"]
        self.assertEqual(preview["selection"]["mode"], "revive_unit_cell")
        self.assertEqual(preview["selection"]["candidates"][0]["id"], leopard.unit_id)
        cell = skill.legal_landings(battle, actor, leopard)[0]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "revive_unit_id": leopard.unit_id,
                               "x": cell.x, "y": cell.y})
        self.assertEqual((actor.stat("attack"), actor.stat("defense"), actor.stat("speed")),
                         (4, 6, 1))
        self.assertEqual((leopard.player_id, leopard.position, leopard.alive), (1, cell, True))
        self.assertEqual((leopard.current_hp, leopard.current_mana),
                         (leopard.max_health, leopard.max_mana()))
        self.assertNotIn(leopard, battle.destroyed_units)

    def test_three_ai_routes_choose_valid_return(self):
        battle, actor, _, leopard = self.board(True)
        leopard.current_hp = 0
        leopard.alive = False
        battle.cleanup_dead_units()
        skill = actor.get_skill("leopard_lotus")
        action = self.skill_action(battle, actor, skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        payloads = [max(standard, key=lambda item: item.score).payload,
                    simple_skill(battle, actor, action), tendency_skill(battle, actor, action)]
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertEqual(payload["revive_unit_id"], leopard.unit_id)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_name_match_includes_destroyed_summon_and_clone(self):
        for is_clone in (False, True):
            with self.subTest(is_clone=is_clone):
                battle, actor, enemy = self.board()
                dead = create_hero("excel_r061", 2)
                dead.name = "豹头人。影"
                dead.is_summon = True
                dead.is_clone = is_clone
                dead.summoner_id = enemy.unit_id
                dead.alive = False
                dead.current_hp = 0
                battle.destroyed_units.append(dead)
                skill = actor.get_skill("leopard_lotus")
                self.assertIn(dead, skill.return_candidates(battle))
                cell = skill.legal_landings(battle, actor, dead)[0]
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": skill.code,
                                       "revive_unit_id": dead.unit_id,
                                       "x": cell.x, "y": cell.y})
                self.assertEqual((dead.player_id, dead.summoner_id),
                                 (actor.player_id, actor.unit_id))
                self.assertTrue(dead.alive)
                self.assertEqual(dead.is_clone, is_clone)

    def test_no_legal_return_cell_still_applies_lotus_exchange(self):
        battle, actor, _, leopard = self.board(True)
        leopard.current_hp = 0
        leopard.alive = False
        battle.cleanup_dead_units()
        skill = actor.get_skill("leopard_lotus")
        with mock.patch.object(skill, "legal_landings", return_value=[]):
            battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                   "skill_code": skill.code})
        self.assertEqual((actor.stat("attack"), actor.stat("defense"), actor.stat("speed")),
                         (4, 6, 1))
        self.assertFalse(leopard.alive)

    def test_split_copies_resources_status_and_independent_skill_uses(self):
        battle, actor, _, = self.board()
        actor.current_hp = 6
        actor.current_mana = 2
        actor.shields = 1
        actor.add_status(StatModifierStatus("豹王印记", attack_delta=2), source=actor)
        actor.get_skill("pierce").uses_this_turn = 1
        split = actor.get_skill("beast_separation")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": split.code, "x": 4, "y": 3})
        body = split.own_copies(battle, actor)[0]
        self.assertTrue(body.is_summon and body.is_unit_copy)
        self.assertFalse(body.is_clone)
        self.assertEqual((actor.position, body.position), (Position(3, 3), Position(4, 3)))
        self.assertEqual((body.current_hp, body.current_mana, body.shields), (6, 2, 1))
        self.assertIs(body.get_status("豹王印记").owner, body)
        self.assertIs(actor.get_status("豹王印记").owner, actor)
        self.assertEqual(body.stat("attack"), actor.stat("attack"))
        self.assertEqual(body.get_skill("pierce").uses_this_turn, 0)
        self.assertNotIn("beast_separation", body.skill_map())
        self.assertTrue(body.can_take_turn_actions(battle))
        self.assertFalse(actor.get_skill("pierce").can_use(battle, actor)[0])
        self.assertFalse(actor.get_skill("leopard_lotus").can_use(battle, actor)[0])
        body.spend_mana(1)
        self.assertEqual(actor.current_mana, 1)
        actor.gain_mana(2)
        self.assertEqual(body.current_mana, 3)
        actor.spend_mana(1)
        self.assertEqual(body.current_mana, 2)
        body.gain_mana(1)
        self.assertEqual(actor.current_mana, 3)

    def test_merge_keeps_real_hero_and_inherits_selected_body_state(self):
        battle, actor, _ = self.board()
        split = actor.get_skill("beast_separation")
        actor.add_status(StatModifierStatus("复制体优势", defense_delta=2), source=actor)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": split.code, "x": 4, "y": 3})
        clone = split.own_copies(battle, actor)[0]
        actor.remove_status(actor.get_status("复制体优势"), battle)
        clone.current_hp = 7
        clone.current_mana = 2
        actor.get_skill("leopard_lotus").uses_this_battle = 1
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        clone.shields = 2
        self.assertTrue(split.can_use(battle, actor)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": split.code, "retain_unit_id": clone.unit_id,
                               "x": clone.position.x, "y": clone.position.y})
        self.assertEqual((actor.position, actor.current_hp, actor.current_mana, actor.shields),
                         (Position(4, 3), 7, 2, 2))
        self.assertTrue(actor.has_status("复制体优势"))
        self.assertEqual(actor.get_skill("leopard_lotus").uses_this_battle, 1)
        self.assertEqual(actor.unit_id in battle.units, True)
        self.assertFalse(split.own_copies(battle, actor))

    def test_copy_survives_skill_effects_and_unlocks_original_skills_only_on_death(self):
        battle, actor, enemy = self.board()
        split = actor.get_skill("beast_separation")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": split.code, "x": 4, "y": 3})
        body = split.own_copies(battle, actor)[0]
        actor.current_hp = 7
        self.assertEqual(body.current_hp, 7)
        battle.resolve_damage(DamageContext(source=enemy, target=body,
                                            attack_power=0, raw_damage=1,
                                            is_skill=True, action_name="复制体受伤"))
        self.assertEqual((actor.current_hp, body.current_hp), (7, 6))
        battle.heal(HealContext(source=actor, target=body, amount=0.5,
                                action_name="友军治疗", tags={"skill"}))
        self.assertEqual((actor.current_hp, body.current_hp), (7, 6.5))
        battle.perform_action({"type": "skill", "unit_id": body.unit_id,
                               "skill_code": "leopard_high_speed"})
        self.assertTrue(body.has_status("高速移动"))
        self.assertFalse(actor.has_status("高速移动"))
        self.assertFalse(actor.get_skill("leopard_lotus").can_use(battle, actor)[0])
        battle.resolve_damage(DamageContext(source=enemy, target=body,
                                            attack_power=0, raw_damage=10,
                                            is_skill=True, action_name="复制体致命伤"))
        self.assertFalse(split.own_copies(battle, actor))
        self.assertTrue(actor.get_skill("leopard_lotus").can_use(battle, actor)[0])

    def test_new_copy_can_act_and_land_real_basic_attack_this_turn(self):
        battle, actor, enemy = self.board()
        enemy.max_health = enemy.current_hp = 10
        split = actor.get_skill("beast_separation")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": split.code, "x": 4, "y": 3})
        clone = split.own_copies(battle, actor)[0]
        self.assertTrue(clone.can_take_turn_actions(battle))
        battle.perform_action({"type": "attack", "unit_id": clone.unit_id,
                               "target_unit_id": enemy.unit_id, "x": 6, "y": 3})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertLess(enemy.current_hp, 10)
        self.assertTrue(clone.alive)
        self.assertEqual(clone.attacks_used, 1)

    def test_split_and_merge_player_preview_and_three_ai_routes(self):
        battle, actor, _ = self.board()
        skill = actor.get_skill("beast_separation")
        action = self.skill_action(battle, actor, skill.code)
        self.assertTrue(action["preview"]["requires_target"])
        self.assertTrue(action["preview"]["cells"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        payloads = [max(standard, key=lambda item: item.score).payload,
                    simple_skill(battle, actor, action), tendency_skill(battle, actor, action)]
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action(payloads[0])
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        action = self.skill_action(battle, actor, skill.code)
        self.assertEqual(action["preview"]["selection"]["mode"], "unit_cell")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        payloads = [max(standard, key=lambda item: item.score).payload,
                    simple_skill(battle, actor, action), tendency_skill(battle, actor, action)]
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_three_ai_routes_formally_execute_signature_actions(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemy = self.board()
                enemy.position = Position(10, 3)
                skill = actor.get_skill("leopard_high_speed")
                action = self.skill_action(battle, actor, skill.code)
                payload = self.route_payload(route, battle, actor, action)
                self.assertIsNotNone(payload)
                battle.perform_action(payload)
                self.assertTrue(actor.has_status("高速移动"))

                battle, actor, _, leopard = self.board(True)
                leopard.current_hp = 0
                leopard.alive = False
                battle.cleanup_dead_units()
                skill = actor.get_skill("leopard_lotus")
                action = self.skill_action(battle, actor, skill.code)
                payload = self.route_payload(route, battle, actor, action)
                self.assertIsNotNone(payload)
                battle.perform_action(payload)
                self.assertTrue(leopard.alive)
                self.assertEqual(leopard.player_id, actor.player_id)

                battle, actor, _ = self.board()
                skill = actor.get_skill("beast_separation")
                action = self.skill_action(battle, actor, skill.code)
                payload = self.route_payload(route, battle, actor, action)
                self.assertIsNotNone(payload)
                battle.perform_action(payload)
                self.assertEqual(len(skill.own_copies(battle, actor)), 1)
                battle.perform_action({"type": "end_turn"})
                battle.perform_action({"type": "end_turn"})
                action = self.skill_action(battle, actor, skill.code)
                payload = self.route_payload(route, battle, actor, action)
                self.assertIsNotNone(payload)
                battle.perform_action(payload)
                self.assertFalse(skill.own_copies(battle, actor))

    @staticmethod
    def route_payload(route, battle, actor, action):
        if route == "simple":
            return simple_skill(battle, actor, action)
        if route == "tendency":
            return tendency_skill(battle, actor, action)
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        return max(candidates, key=lambda item: item.score).payload if candidates else None


if __name__ == "__main__":
    unittest.main()
