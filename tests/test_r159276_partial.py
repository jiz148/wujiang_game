"""R159 completed kit and R276 confirmed partial rules."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, DamageContext, Position, Skill, Unit
from wujiang.tactical.heroes.goblin_r276 import GoblinUnstoppableSkillsTrait
from wujiang.tactical.heroes.mr_s_r159 import MrSSpellTrait
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes


class ProbeSpell(Skill):
    def __init__(self):
        super().__init__("probe_spell", "测试伤害", "对一名敌人造成2伤。",
                         mana_cost=1, target_mode="enemy")

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict):
        return [battle.get_unit(payload["target_unit_id"])]

    def execute(self, battle: Battle, actor: Unit, payload: dict) -> None:
        target = battle.get_unit(payload["target_unit_id"])
        action = battle.resolving_action
        battle.resolve_damage(DamageContext(
            source=actor, target=target, raw_damage=2, attack_power=0,
            is_skill=True, action_name=self.name,
            ignore_magic_immunity=bool(action and action.payload.get("ignore_magic_immunity")),
        ))


class R159276ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(code: str):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(code, "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        actor.current_mana = max(actor.current_mana, 2)
        enemy.max_health = enemy.current_hp = 10
        actor.skills.append(ProbeSpell().bind(actor))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": "probe_spell", "target_unit_id": enemy.unit_id}
        return battle, actor, enemy, payload

    def test_completed_s_kit_and_hidden_goblin(self):
        mr = create_hero("excel_r159", 1)
        goblin = create_hero("excel_r276", 1)
        self.assertEqual(["MrSSpellTrait"], [type(item).__name__ for item in mr.traits])
        self.assertEqual(["r159_coincidence", "r159_substitute", "r159_guidance",
                          "r159_story_break"], [skill.code for skill in mr.skills])
        self.assertTrue(any(isinstance(item, GoblinUnstoppableSkillsTrait)
                            for item in goblin.traits))
        self.assertEqual(["evasion", "goblin_dismiss", "fly_leap", "goblin_beg",
                          "goblin_greed", "goblin_trick"],
                         [skill.code for skill in goblin.skills])
        visible = {item["code"] for item in list_heroes()}
        self.assertIn("excel_r159", visible)
        self.assertNotIn("excel_r276", visible)

    def test_both_owners_paid_skills_bypass_magic_immunity(self):
        for code in ("excel_r159", "excel_r276"):
            with self.subTest(code=code):
                battle, actor, enemy, payload = self.board(code)
                enemy.magic_immunity = True
                declared = battle.build_queued_action(payload)
                self.assertTrue(declared.payload["ignore_magic_immunity"])
                self.assertTrue(actor.get_skill("probe_spell").ignores_magic_immunity_for_payload(
                    battle, actor, payload))
                battle.perform_action(payload)
                while battle.pending_chain is not None:
                    battle.perform_action({"type": "chain_skip"})
                self.assertEqual(8, enemy.current_hp)
                self.assertEqual(1, actor.get_skill("probe_spell").uses_this_battle)

    def test_r159_enemy_chain_blocked_but_not_ordinary_attack(self):
        battle, actor, enemy, payload = self.board("excel_r159")
        skill_action = battle.build_queued_action(payload)
        trait = next(item for item in actor.traits if isinstance(item, MrSSpellTrait))
        actor.traits.remove(trait)
        try:
            self.assertTrue(battle.available_reaction_options(enemy, skill_action))
        finally:
            actor.traits.append(trait)
        self.assertFalse(battle.available_reaction_options(enemy, skill_action))
        attack_action = battle.build_queued_action({"type": "attack", "unit_id": actor.unit_id,
                                                    "target_unit_id": enemy.unit_id})
        self.assertTrue(battle.available_reaction_options(enemy, attack_action))

    def test_r276_does_not_suppress_enemy_reactions(self):
        battle, actor, enemy, payload = self.board("excel_r276")
        skill_action = battle.build_queued_action(payload)
        self.assertTrue(battle.available_reaction_options(enemy, skill_action))
        self.assertFalse(any(isinstance(item, MrSSpellTrait) for item in actor.traits))


if __name__ == "__main__":
    unittest.main()
