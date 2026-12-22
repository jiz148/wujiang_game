"""R289 saved-answer completion: contracts, single-target swallow, and cell pain."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, StatusEffect
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R289Completion(unittest.TestCase):
    @staticmethod
    def board(enemy_code="elite_soldier"):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r289", enemy_code)
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        actor.max_health = enemy.max_health = 12
        actor.current_hp = enemy.current_hp = 12
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(20):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R289 chain did not settle")

    @staticmethod
    def suppress_target_magic_immunity(actor, target):
        status = StatusEffect("定向场景：魔免暂失")
        status.suppresses_magic_immunity = True
        target.add_status(status, source=actor)

    def test_contract_percentage_preview_range_cooldown_and_formal_hp(self):
        battle, actor, enemy = self.board()
        actor.current_hp, enemy.current_hp = 10, 8
        skill = actor.get_skill("meteor_contract")
        preview = skill.preview(battle, actor)
        self.assertEqual((preview["selection"]["options"][0]["code"],
                          preview["selection"]["options"][-1]["code"]), ("0", "100"))
        self.assertFalse(skill.can_use(battle, actor, {"target_unit_id": enemy.unit_id,
                                                      "choice_code": "101"})[0])
        payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                   "target_unit_id": enemy.unit_id, "choice_code": "50"}
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual((actor.current_hp, enemy.current_hp), (5, 4))
        self.assertGreater(skill.cooldown_remaining, 0)

    def test_contract_board_option_against_fire_bamboo(self):
        for percent in (0, 29, 50, 100):
            with self.subTest(percent=percent):
                battle, actor, enemy = self.board("excel_r334")
                actor.current_hp, enemy.current_hp = 10, 8
                skill = actor.get_skill("meteor_contract")
                selection = skill.preview(battle, actor)["selection"]
                self.assertEqual((selection["mode"], selection["requires_unit"]), ("option", True))
                code = next(o["code"] for o in selection["options"] if o["label"] == f"{percent}%")
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                                       "option_code": code, "target_unit_id": enemy.unit_id})
                self.settle(battle)
                self.assertEqual((actor.current_hp, enemy.current_hp), (10 * percent / 100, 8 * percent / 100))
                self.assertTrue(any(f"契约{percent}%" in line for line in battle.logs))

    def test_contract_invalid_board_options_and_missing_target_are_rejected(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("meteor_contract")
        for invalid in ("", "-1", "50.5", "101", "50%%"):
            self.assertFalse(skill.can_use(battle, actor, {"target_unit_id": enemy.unit_id,
                                                          "option_code": invalid})[0])
        self.assertFalse(skill.can_use(battle, actor, {"option_code": "50"})[0])
        self.assertEqual(skill.percentage({"percentage": 0}), 0)

    def test_contract_scales_independent_body_pools_without_breaking_total(self):
        battle, actor, enemy = self.board("excel_r171")
        self.suppress_target_magic_immunity(actor, enemy)
        trait = next(component for component in enemy.iter_components()
                     if component.public_cell_health(battle) is not None)
        before = dict(trait.cell_hp)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "meteor_contract",
                               "target_unit_id": enemy.unit_id, "choice_code": "50"})
        self.settle(battle)
        self.assertEqual(trait.cell_hp,
                         {key: round(value * 0.5, 4) for key, value in before.items()})
        self.assertEqual(enemy.current_hp, sum(trait.cell_hp.values()))

    def test_swallow_paid_and_free_cost_attack_opportunity_single_target(self):
        battle, actor, enemy = self.board()
        actor.current_mana = 2
        enemy.shields = 1
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": "meteor_swallow", "target_unit_id": enemy.unit_id,
                   "choice_code": "free"}
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual((actor.current_mana, actor.attacks_used), (2, 1))
        damage = battle.damage_rule.calculate_damage(2, enemy.stat("defense"))
        self.assertEqual((enemy.current_hp, enemy.shields), (12 - damage, 0))
        self.assertFalse(actor.get_skill("meteor_swallow").can_use(battle, actor, payload)[0])
        payload["choice_code"] = "paid"
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual((actor.current_mana, actor.attacks_used, enemy.current_hp), (1, 1, 12 - 2 * damage))

    def test_swallow_board_options_spend_only_the_selected_resource(self):
        for code, mana, remaining, attacks in (("free", 0, 0, 1), ("free", 2, 2, 1), ("paid", 2, 1, 0)):
            with self.subTest(code=code, mana=mana):
                battle, actor, enemy = self.board()
                actor.current_mana = mana
                skill = actor.get_skill("meteor_swallow")
                selection = skill.preview(battle, actor)["selection"]
                self.assertIn(code, [entry["code"] for entry in selection["options"]])
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                                       "option_code": code, "target_unit_id": enemy.unit_id})
                self.settle(battle)
                self.assertEqual((actor.current_mana, actor.attacks_used), (remaining, attacks))
                self.assertLess(enemy.current_hp, 12)

    def test_swallow_cannot_evade_and_does_not_expand_arc_to_second_enemy(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r289", ["elite_soldier", "elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        enemies = list(battle.player_units(2))
        actor.position, enemies[0].position, enemies[1].position = (
            Position(3, 3), Position(3, 2), Position(4, 2))
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 12
        actor.current_mana = 2
        enemies[0].dodge_charges = 1
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "meteor_swallow",
                               "target_unit_id": enemies[0].unit_id,
                               "choice_code": "paid"})
        self.settle(battle)
        damage = battle.damage_rule.calculate_damage(2, enemies[0].stat("defense"))
        self.assertEqual((enemies[0].current_hp, enemies[0].dodge_charges), (12 - damage, 1))
        self.assertEqual(enemies[1].current_hp, 12)

    def test_pain_reset_on_direct_hp_change_and_unlock_next_owner_turn(self):
        battle, actor, enemy = self.board()
        pain = actor.get_skill("meteor_equal_pain")
        pain.uses_this_battle, pain.cooldown_remaining = 1, 2
        actor.current_hp = 7
        self.assertEqual((pain.uses_this_battle, pain.cooldown_remaining), (0, 0))
        self.assertFalse(pain.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(pain.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        self.assertTrue(pain.can_use(battle, actor)[0])

    def test_pain_r171_declares_one_cell_and_preserves_other_cell_hp(self):
        battle, actor, enemy = self.board("excel_r171")
        self.suppress_target_magic_immunity(actor, enemy)
        actor.current_hp = 0.5
        trait = next(component for component in enemy.iter_components()
                     if component.public_cell_health(battle) is not None)
        selected = battle.unit_cells(enemy)[0]
        before = dict(trait.cell_hp)
        next(trait for trait in actor.traits if type(trait).__name__ == "MeteorPainResetTrait").on_owner_turn_start(battle)
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": "meteor_equal_pain", "target_unit_id": enemy.unit_id,
                   "x": selected.x, "y": selected.y}
        battle.perform_action(payload)
        self.settle(battle)
        selected_offset = trait.offset_for(selected)
        self.assertEqual((actor.current_hp, trait.cell_hp[selected_offset]), (0.75, 0.75))
        self.assertEqual({key: value for key, value in trait.cell_hp.items() if key != selected_offset},
                         {key: value for key, value in before.items() if key != selected_offset})
        self.assertEqual(enemy.current_hp, sum(trait.cell_hp.values()))

    def test_three_ai_routes_have_legal_contract_swallow_and_cell_pain(self):
        for skill_code in ("meteor_contract", "meteor_swallow", "meteor_equal_pain"):
            for route in ("standard", "simple", "tendency"):
                with self.subTest(skill=skill_code, route=route):
                    battle, actor, enemy = self.board("excel_r171" if skill_code == "meteor_equal_pain"
                                                      else "elite_soldier")
                    enemy.max_health = enemy.current_hp = 20
                    if skill_code == "meteor_equal_pain":
                        self.suppress_target_magic_immunity(actor, enemy)
                        actor.current_hp = 0.5
                        next(trait for trait in actor.traits if type(trait).__name__ == "MeteorPainResetTrait").on_owner_turn_start(battle)
                    action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                                  if item.get("code") == skill_code)
                    standard = build_skill_candidates(battle, actor, action,
                                                      difficulty_profile("standard"), instant_only=False)
                    payload = (max(standard, key=lambda item: item.score).payload if route == "standard" and standard
                               else simple_skill(battle, actor, action) if route == "simple"
                               else tendency_skill(battle, actor, action))
                    self.assertIsNotNone(payload)
                    self.assertTrue(actor.get_skill(skill_code).can_use(battle, actor, payload)[0])
                    if skill_code == "meteor_equal_pain":
                        self.assertIn("x", payload)
                    before = (actor.current_hp, enemy.current_hp)
                    battle.perform_action(payload)
                    self.settle(battle)
                    self.assertNotEqual((actor.current_hp, enemy.current_hp), before)
