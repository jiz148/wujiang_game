"""Power reductions happen before defense. An explicit HP cost has no power."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position, QueuedAction
from wujiang.tactical.heroes.camel_dog import CamelArmorStatus
from wujiang.tactical.heroes.puppet_twelve import PuppetCopyUnit
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.heroes.shadow_god_king import ShadowGuardReduction
from wujiang.tactical.heroes.special_force_shield_zero import ShieldZeroEnergyField
from wujiang.tactical.heroes.wind_city_gate import WindGateGuardField
from wujiang.tactical.prediction import prediction_rules, prediction_session
from wujiang.tactical.rooms.ai_probe import ai_probe_rollback


class DefensivePowerModifierTests(unittest.TestCase):
    @staticmethod
    def board(code, enemy_code="bard"):
        battle = create_battle(code, enemy_code)
        actor, enemy = battle.player_units(1)[0], battle.player_units(2)[0]
        battle.width = battle.height = 16
        actor.position, enemy.position = Position(5, 5), Position(4, 5)
        actor.max_health = actor.current_hp = 5
        enemy.max_health = enemy.current_hp = 5
        return battle, actor, enemy

    @staticmethod
    def hit(battle, source, target, power, *, skill=False, raw=None, hits=1):
        return battle.resolve_damage(DamageContext(
            source=source, target=target, attack_power=power, defense_override=4,
            is_skill=skill, action_name="伤害值验证", raw_damage=raw, area_cell_hits=hits,
        ))

    def test_camel_armor_reduces_basic_power_only_and_keeps_skill_halving(self):
        battle, dog, enemy = self.board("excel_r081")
        dog.add_status(CamelArmorStatus(), source=dog)
        ordinary = self.hit(battle, enemy, dog, 6)
        self.assertEqual((ordinary.attack_power, ordinary.actual_damage), (4, 0.5))
        skill = self.hit(battle, enemy, dog, 4, skill=True)
        self.assertEqual((skill.attack_power, skill.actual_damage), (4, 0.25))
        self.assertEqual(self.hit(battle, enemy, dog, 0, raw=0.25).actual_damage, 0.25)

    def test_shadow_guard_only_changes_one_hit_from_its_own_declaration(self):
        battle, king, enemy = self.board("excel_r365")
        king.add_status(ShadowGuardReduction("guarded"), source=king)
        queued = QueuedAction("attack", enemy.unit_id, "普攻", 1, {"declaration_id": "another"})
        battle.resolving_action = queued
        self.assertEqual(self.hit(battle, enemy, king, 5).actual_damage, 1)
        queued.payload["declaration_id"] = "guarded"
        reduced = self.hit(battle, enemy, king, 5)
        self.assertEqual((reduced.attack_power, reduced.actual_damage), (4, 0.5))
        self.assertFalse(king.has_status("影的加护减伤"))
        self.assertEqual(self.hit(battle, enemy, king, 5).actual_damage, 1)

    def test_shadow_guard_can_chain_against_puppet_skill_damage(self):
        battle, king, root = self.board("excel_r365", "excel_r307")
        root.position = Position(2, 2)
        battle.configure_turn_order([root.unit_id, king.unit_id])
        battle.start_current_turn()
        copy = PuppetCopyUnit(2, root)
        battle.summon_unit(copy, Position(4, 5), summoner=root)
        copy.turn_ready = True
        battle.perform_action({"type": "skill", "unit_id": copy.unit_id, "skill_code": "puppet_surprise"})
        self.assertIsNotNone(battle.pending_chain)
        options = battle.pending_chain.options_by_unit[king.unit_id]
        self.assertIn("shadow_guard", {option.action_code for option in options})
        mana = king.current_mana
        battle.perform_action({"type": "chain_react", "unit_id": king.unit_id,
                               "action_code": "shadow_guard"})
        for _ in range(8):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        self.assertIsNone(battle.pending_chain)
        self.assertFalse(copy.alive)
        self.assertEqual((king.current_hp, king.current_mana), (4.5, mana))

    def test_wind_gate_changes_nearby_power_after_area_hits_but_excludes_itself(self):
        battle, gate, enemy = self.board("excel_r387")
        battle.add_field_effect(WindGateGuardField(gate.unit_id), source=gate)
        hit = self.hit(battle, gate, enemy, 5, skill=True, hits=2)
        self.assertEqual((hit.attack_power, hit.actual_damage), (4, 0.5))
        self.assertEqual(self.hit(battle, gate, enemy, 0, raw=0.25).actual_damage, 0.25)
        self.assertEqual(self.hit(battle, enemy, gate, 6).attack_power, 6)
        enemy.position = Position(0, 0)
        self.assertEqual(self.hit(battle, gate, enemy, 6).actual_damage, 1)

    def test_energy_shield_forecast_reduces_power_before_independent_block_chances(self):
        battle, guard, enemy = self.board("excel_r315", "excel_r289")
        field = ShieldZeroEnergyField(guard.unit_id)
        battle.add_field_effect(field, source=guard)
        field.active = True
        with (mock.patch.dict(os.environ, WUJIANG_AI_EXPECTATION_METHOD="direct"),
              prediction_rules(True), prediction_session(enemy.player_id), ai_probe_rollback(battle),
              mock.patch.object(battle, "roll_chance", side_effect=AssertionError("probe rolled"))):
            ordinary = self.hit(battle, enemy, guard, 5)
            self.assertEqual((ordinary.attack_power, ordinary.actual_damage), (4, 0.25))
            battle.resolving_action = QueuedAction(
                "skill", enemy.unit_id, "秘剑。燕反", 1,
                {"skill_code": "meteor_swallow", "target_unit_id": guard.unit_id},
                target_unit_ids=[guard.unit_id],
            )
            directed = self.hit(battle, enemy, guard, 5, skill=True)
            self.assertAlmostEqual(directed.actual_damage, 0.5 * 0.5 * (2 / 3), places=4)
        self.assertEqual(guard.current_hp, 5)
        self.assertFalse(field.single_skill_outcomes)


if __name__ == "__main__":
    unittest.main()
