"""R315 shared resources and all source-specific abilities."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position, Skill
from wujiang.tactical.heroes.ai_policy import object_owned_optional_choice
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.special_force_energy import add_energy, energy_of
from wujiang.tactical.heroes.special_force_energy import NewEnergySkill
from wujiang.tactical.heroes.special_force_shield_zero import ShieldZeroEnergyField
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class _UsedUltimate(Skill):
    is_ultimate = True

    def __init__(self):
        super().__init__("r315_fixture_ultimate", "验证大招", "已使用的大招。",
                         max_uses_per_battle=1, target_mode="self")

    def execute(self, battle, actor, payload):
        pass


class R315ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(with_ally=True):
        team = ["excel_r315", "excel_r312"] if with_ally else ["excel_r315"]
        battle = create_battle(team, ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r315")
        ally = next((unit for unit in battle.player_units(1) if unit is not actor), None)
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(8, 8)
        if ally is not None:
            ally.position = Position(4, 2)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id]
                                    + ([ally.unit_id] if ally else []))
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def candidates(battle, actor, code):
        skill = actor.get_skill(code)
        action = next(row for row in battle.action_snapshot_for(actor)["actions"]
                      if row.get("code") == code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        assert standard
        return skill, [max(standard, key=lambda item: item.score).payload,
                       simple_skill(battle, actor, action), tendency_skill(battle, actor, action)]

    def test_exact_hidden_kit_and_two_by_two_energy_cap(self):
        actor = create_hero("excel_r315", 1)
        self.assertEqual((actor.footprint_width, actor.footprint_height), (2, 2))
        self.assertEqual(set(actor.skill_map()), {
            "special_new_energy", "ion_shield", "quantum_shield", "special_energy_exchange",
            "zero_energy_wave",
            "zero_energy_shield",
            "zero_em_shock",
            "zero_ton_charge",
        })
        self.assertEqual(actor.current_mana, 0)
        self.assertEqual(add_energy(actor, 9), 6)
        self.assertEqual(energy_of(actor), 6)
        self.assertTrue(any(entry["code"] == "excel_r315" for entry in list_heroes()))

    def test_formal_self_charge_and_three_ai_routes(self):
        battle, actor, ally, enemy = self.board()
        skill, payloads = self.candidates(battle, actor, "special_new_energy")
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": actor.unit_id})
        self.assertEqual(energy_of(actor), 1)
        self.assertFalse(skill.can_use(battle, actor)[0])

    def test_three_ai_routes_exchange_and_formal_number_choice(self):
        battle, actor, ally, enemy = self.board()
        add_energy(actor, 4)
        skill, payloads = self.candidates(battle, actor, "special_energy_exchange")
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertEqual(payload["target_unit_id"], ally.unit_id)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action(payloads[0])
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        choice = object_owned_optional_choice(battle, actor, prompt)
        self.assertIn(choice, prompt["options"])
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": choice})
        self.assertGreater(energy_of(ally), 0)
        self.assertEqual(energy_of(actor) + energy_of(ally), 4)

    def test_free_ion_and_quantum_reactions_at_zero_mana(self):
        battle, actor, ally, enemy = self.board()
        queued = battle.build_skill_effect_action(
            actor=enemy, display_name="验证来袭", effect_code="r315_probe",
            payload={"cells": [actor.position.to_dict()], "attack_power": 4,
                     "tags": ["skill"]}, target_cells=battle.unit_cells(actor), speed=1,
        )
        payload = {"target_unit_id": actor.unit_id}
        for code in ("ion_shield", "quantum_shield"):
            skill = actor.get_skill(code)
            self.assertEqual(skill.mana_cost, 0)
            self.assertTrue(skill.can_react_with_payload(battle, actor, queued, payload)[0])
            before = actor.current_mana
            skill.prepay_resources(battle, actor, payload)
            skill.react(battle, actor, payload, queued)
            self.assertEqual(actor.current_mana, before)
            battle.expire_chain_temporary_statuses()

    def test_only_true_nearby_enemy_hero_death_resets_used_ultimate(self):
        battle, actor, ally, enemy = self.board()
        ultimate = _UsedUltimate().bind(actor)
        actor.skills.append(ultimate)
        ultimate.uses_this_battle = 1
        ultimate.cooldown_remaining = 2
        actual_ultimate = actor.get_skill("zero_em_shock")
        actual_ultimate.uses_this_battle = 1
        actual_ultimate.cooldown_remaining = 2
        enemy.current_hp = 0.1
        battle.resolve_damage(DamageContext(source=actor, target=enemy,
                                            attack_power=0, raw_damage=1,
                                            is_skill=True, action_name="远处击破"))
        self.assertEqual(ultimate.uses_this_battle, 1)
        self.assertEqual(actual_ultimate.uses_this_battle, 1)

        battle, actor, ally, enemy = self.board()
        ultimate = _UsedUltimate().bind(actor)
        actor.skills.append(ultimate)
        ultimate.uses_this_battle = 1
        ultimate.cooldown_remaining = 2
        actual_ultimate = actor.get_skill("zero_em_shock")
        actual_ultimate.uses_this_battle = 1
        actual_ultimate.cooldown_remaining = 2
        enemy.position = Position(5, 3)
        enemy.current_hp = 0.1
        battle.resolve_damage(DamageContext(source=actor, target=enemy,
                                            attack_power=0, raw_damage=1,
                                            is_skill=True, action_name="近处击破"))
        self.assertEqual((ultimate.uses_this_battle, ultimate.cooldown_remaining), (0, 0))
        self.assertEqual((actual_ultimate.uses_this_battle,
                          actual_ultimate.cooldown_remaining), (0, 0))

    def test_energy_wave_four_cell_line_damage_and_three_ai_routes(self):
        battle, actor, ally, enemy = self.board(with_ally=False)
        enemy.position = Position(5, 2)
        enemy.max_health = enemy.current_hp = 20
        add_energy(actor, 2)
        skill, payloads = self.candidates(battle, actor, "zero_energy_wave")
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertEqual(len(payload["cells"]), 4)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        selected = next(cells for cells in skill.patterns(battle, actor)
                        if cells == [Position(x, 2) for x in range(4, 8)])
        before = enemy.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [cell.to_dict() for cell in selected]})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertLess(enemy.current_hp, before)
        self.assertEqual(energy_of(actor), 0)
        self.assertFalse(skill.can_use(battle, actor)[0])

    def test_energy_shield_next_global_turn_dynamic_allies_and_damage(self):
        battle, actor, ally, enemy = self.board()
        ally.position = Position(7, 2)
        ally.max_health = ally.current_hp = 10
        add_energy(actor, 1)
        skill, payloads = self.candidates(battle, actor, "zero_energy_shield")
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        battle.perform_action(payloads[0])
        field = next(effect for effect in battle.field_effects
                     if isinstance(effect, ShieldZeroEnergyField))
        self.assertFalse(field.active)
        self.assertEqual(energy_of(actor), 0)
        ally.position = Position(5, 2)
        battle.perform_action({"type": "end_turn"})
        self.assertTrue(field.active)
        self.assertTrue(field.protects(battle, ally))
        with mock.patch.object(battle, "roll_chance", return_value=False):
            hit = battle.resolve_damage(DamageContext(source=enemy, target=ally,
                                                      attack_power=5, defense_override=4,
                                                      is_skill=False, action_name="盾测试"))
            self.assertEqual((hit.attack_power, ally.current_hp), (4, 9.5))
            battle.resolve_damage(DamageContext(source=enemy, target=ally,
                                                attack_power=0, raw_damage=0.25,
                                                is_skill=False, action_name="明确扣血"))
        self.assertEqual(ally.current_hp, 9.25)
        ally.position = Position(7, 2)
        self.assertFalse(field.protects(battle, ally))
        battle.resolve_damage(DamageContext(source=enemy, target=ally,
                                            attack_power=5, defense_override=4,
                                            is_skill=False, action_name="盾外测试"))
        self.assertEqual(ally.current_hp, 8.25)
        battle.perform_action({"type": "end_turn"})
        self.assertNotIn(field, battle.field_effects)

    def test_energy_shield_ai_preserves_counters_until_ally_is_wounded(self):
        battle, actor, ally, enemy = self.board()
        enemy.position = Position(6, 2)
        add_energy(actor, 1)
        shield = actor.get_skill("zero_energy_shield")
        charge = actor.get_skill("special_new_energy")
        shield_payload = {"type": "skill", "unit_id": actor.unit_id,
                          "skill_code": shield.code}
        charge_payload = {"type": "skill", "unit_id": actor.unit_id,
                          "skill_code": charge.code,
                          "target_unit_id": actor.unit_id}
        self.assertLess(shield.ai_payload_value(battle, actor, shield_payload),
                        charge.ai_payload_value(battle, actor, charge_payload))
        ally.current_hp = ally.max_health / 4
        self.assertGreater(shield.ai_payload_value(battle, actor, shield_payload),
                           charge.ai_payload_value(battle, actor, charge_payload))

    def test_energy_shield_half_chance_can_block_after_reduction(self):
        battle, actor, ally, enemy = self.board()
        add_energy(actor, 1)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "zero_energy_shield"})
        battle.perform_action({"type": "end_turn"})
        before = ally.current_hp
        with mock.patch.object(battle, "roll_chance", return_value=True) as roll:
            battle.resolve_damage(DamageContext(source=enemy, target=ally,
                                                attack_power=5, defense_override=4,
                                                is_skill=False, action_name="盾完全格挡"))
        self.assertEqual(ally.current_hp, before)
        self.assertTrue(any("能源盾伤害无效判定" in str(call)
                            for call in roll.call_args_list))

    def test_energy_shield_can_cancel_single_target_enemy_skill(self):
        battle = create_battle(["excel_r315"], ["excel_r289"])
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(2, 2), Position(4, 3)
        actor.max_health = actor.current_hp = 10
        enemy.current_mana = 3
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        add_energy(actor, 1)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "zero_energy_shield"})
        battle.perform_action({"type": "end_turn"})
        with mock.patch.object(battle, "roll_chance", return_value=True) as roll:
            battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                                   "skill_code": "meteor_swallow",
                                   "target_unit_id": actor.unit_id,
                                   "choice_code": "paid"})
            for _ in range(20):
                if battle.pending_chain is None:
                    break
                battle.perform_action({"type": "chain_skip"})
        self.assertEqual(actor.current_hp, 10)
        self.assertTrue(any("能源盾单体技能无效判定" in str(call)
                            for call in roll.call_args_list))

    def test_em_shock_pierces_shield_seals_two_enemy_turns_and_three_ai(self):
        battle, actor, ally, enemy = self.board(with_ally=False)
        enemy.position = Position(4, 2)
        enemy.shields = enemy.protection_shields = 1
        active = NewEnergySkill().bind(enemy)
        enemy.skills.append(active)
        skill, payloads = self.candidates(battle, actor, "zero_em_shock")
        self.assertTrue(skill.is_ultimate)
        self.assertFalse(skill.directly_damages_on_use())
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertEqual(len(payload["cells"]), 4)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        selected = next(cells for cells in skill.patterns(battle, actor)
                        if Position(4, 2) in cells and not any(
                            cell in battle.unit_cells(actor) for cell in cells))
        before_hp = enemy.current_hp
        with mock.patch.object(battle, "resolve_damage", wraps=battle.resolve_damage) as resolve_damage:
            battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                   "skill_code": skill.code,
                                   "cells": [cell.to_dict() for cell in selected]})
            while battle.pending_chain is not None:
                battle.perform_action({"type": "chain_skip"})
        resolve_damage.assert_not_called()
        self.assertEqual(enemy.current_hp, before_hp)
        status = enemy.get_status("电磁震荡禁用")
        self.assertIsNotNone(status)
        self.assertEqual(enemy.total_shields(), 0)
        self.assertTrue(enemy.cannot_move)
        self.assertFalse(active.can_use(battle, enemy)[0])
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(status.duration, 1)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertIsNone(enemy.get_status("电磁震荡禁用"))

    def test_em_shock_obeys_magic_immunity(self):
        battle, actor, ally, enemy = self.board(with_ally=False)
        enemy.position = Position(4, 2)
        enemy.magic_immunity = True
        skill = actor.get_skill("zero_em_shock")
        selected = next(cells for cells in skill.patterns(battle, actor)
                        if Position(4, 2) in cells)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [cell.to_dict() for cell in selected]})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertIsNone(enemy.get_status("电磁震荡禁用"))

    def test_ton_charge_pushes_two_enemies_and_chains_contact_damage(self):
        battle = create_battle(["excel_r315"], ["elite_soldier", "elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        enemies = list(battle.player_units(2))
        actor.position = Position(2, 2)
        enemies[0].position, enemies[1].position = Position(4, 2), Position(5, 3)
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 10
        battle.configure_turn_order([actor.unit_id] + [enemy.unit_id for enemy in enemies])
        battle.start_current_turn()
        add_energy(actor, 3)
        skill, payloads = self.candidates(battle, actor, "zero_ton_charge")
        for payload in payloads:
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        route = [Position(x, 2) for x in range(3, 9)]
        self.assertIn(route, skill.paths(battle, actor))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [cell.to_dict() for cell in route]})
        for _ in range(30):
            if battle.pending_chain is None and not battle.pending_followup_actions:
                break
            if battle.pending_chain is not None:
                battle.perform_action({"type": "chain_skip"})
            else:
                battle.advance_followup_actions()
        self.assertEqual(actor.position, Position(7, 2))
        self.assertEqual({enemy.position for enemy in enemies},
                         {Position(9, 2), Position(9, 3)})
        self.assertTrue(all(enemy.current_hp < 10 for enemy in enemies))
        self.assertEqual(energy_of(actor), 0)

    def test_ton_charge_stops_before_invincible_unit(self):
        battle, actor, ally, enemy = self.board(with_ally=False)
        enemy.position = Position(4, 2)
        enemy.magic_immunity = enemy.physical_immunity = True
        add_energy(actor, 3)
        route = [Position(x, 2) for x in range(3, 7)]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "zero_ton_charge",
                               "cells": [cell.to_dict() for cell in route]})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertEqual(actor.position, Position(2, 2))
        self.assertEqual(enemy.position, Position(4, 2))
        self.assertEqual(energy_of(actor), 0)

    def test_three_ai_routes_formally_cast_ton_charge(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, ally, enemy = self.board(with_ally=False)
                enemy.position = Position(4, 2)
                enemy.max_health = enemy.current_hp = 10
                add_energy(actor, 3)
                skill, payloads = self.candidates(battle, actor, "zero_ton_charge")
                payload = payloads[("standard", "simple", "tendency").index(route)]
                self.assertIsNotNone(payload)
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
                battle.perform_action(payload)
                for _ in range(20):
                    if battle.pending_chain is None and not battle.pending_followup_actions:
                        break
                    if battle.pending_chain is not None:
                        battle.perform_action({"type": "chain_skip"})
                    else:
                        battle.advance_followup_actions()
                self.assertNotEqual(actor.position, Position(2, 2))
                self.assertEqual(energy_of(actor), 0)


if __name__ == "__main__":
    unittest.main()
