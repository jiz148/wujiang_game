"""R175 answered shield and both complete forms through formal actions."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position, ReactionWindow
from wujiang.tactical.heroes.common import PassiveProtectionSkill
from wujiang.tactical.heroes.hope_emperor_r175 import HopeLightningMark
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.rooms.ai import build_reaction_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_react
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_react


class R175CompletionTests(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r175", "elite_soldier"], ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r175")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(3, 4), Position(4, 3)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        for _ in range(30):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("连锁未结算")

    def test_exact_source_and_first_form_name(self):
        actor = create_hero("excel_r175", 1)
        self.assertIn('名字改为“希望皇。究极霍普”', actor.raw_skill_text)
        self.assertEqual(len(actor.skills), 10)
        battle, actor, _, _ = self.board()
        actor.mana_points = 10
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_ultimate"})
        self.settle(battle)
        self.assertEqual(actor.name, "希望皇。究极霍普")
        self.assertTrue(actor.get_skill("hope_flash").can_use(battle, actor)[0] is False)
        actor.mana_points = 2
        self.assertTrue(actor.get_skill("hope_flash").can_use(battle, actor)[0])

    def test_strange_shield_fixed_one_point_for_multiple_allies(self):
        battle, actor, ally, enemy = self.board()
        actor.mana_points = 1
        def hurt_area(current_battle, source, pending):
            for target_id in pending.target_unit_ids:
                current_battle.resolve_damage(DamageContext(
                    source=source, target=current_battle.units[target_id], attack_power=8,
                    is_skill=True, action_name="范围试验", tags={"skill"}))

        queued = battle.build_skill_effect_action(
            actor=enemy, display_name="范围试验", effect_code="trial",
            target_units=[actor, ally], include_cell_units=False, hostile=True,
            effect_resolver=hurt_area)
        skill = actor.get_skill("hope_strange_shield")
        preview = skill.reaction_preview(battle, actor, queued)
        self.assertEqual(set(preview["target_unit_ids"]), {actor.unit_id, ally.unit_id})
        option = {"action_code": skill.code, "preview": preview, "mana_cost": 0}
        battle.pending_chain = ReactionWindow(actor.player_id, queued, [actor.unit_id], {})
        candidates = build_reaction_candidates(
            battle, actor, queued, option, difficulty_profile("standard"))
        self.assertTrue(candidates)
        payload = candidates[0].payload
        self.assertEqual(set(payload["target_unit_ids"]), {actor.unit_id, ally.unit_id})
        for choose in (simple_react, tendency_react):
            lightweight = choose(battle, actor, [option], "simple")
            self.assertEqual(lightweight["action_code"], skill.code)
            self.assertEqual(set(lightweight["target_unit_ids"]), {actor.unit_id, ally.unit_id})
        self.assertTrue(skill.can_react_with_payload(battle, actor, queued, payload)[0])
        skill.prepay_resources(battle, actor, payload)
        skill.react(battle, actor, payload, queued)
        self.assertEqual(actor.mana_points, 0)
        self.assertEqual(actor.temporary_shields, 1)
        self.assertEqual(ally.temporary_shields, 1)
        self.assertFalse(skill.can_react_to(battle, actor, queued)[0])

    def test_strange_shield_is_available_in_a_real_enemy_attack_chain(self):
        battle, actor, _, enemy = self.board()
        battle.configure_turn_order([enemy.unit_id, actor.unit_id])
        battle.start_current_turn()
        actor.mana_points = 1
        battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                               "target_unit_id": actor.unit_id,
                               "x": actor.position.x, "y": actor.position.y})
        self.assertIsNotNone(battle.pending_chain)
        self.assertIn("hope_strange_shield",
                      {option.action_code for option in battle.pending_chain.options_by_unit[actor.unit_id]})
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "hope_strange_shield",
                               "target_unit_ids": [actor.unit_id]})
        self.assertEqual(actor.mana_points, 0)
        self.settle(battle)

    def test_flash_marks_and_final_form_movement(self):
        battle, actor, _, enemy = self.board()
        actor.mana_points = 10
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_ultimate"})
        self.settle(battle)
        actor.mana_points = 10
        attack_before = actor.attack_actions_per_turn()
        move_before = actor.normal_move_actions_per_turn()
        for _ in range(5):
            battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                   "skill_code": "hope_flash"})
            self.settle(battle)
        self.assertEqual(actor.mana_points, 0)
        self.assertEqual(actor.attack_actions_per_turn(), attack_before + 5)
        self.assertEqual(actor.normal_move_actions_per_turn(), move_before + 5)
        self.assertEqual(sum(isinstance(status, HopeLightningMark) for status in actor.statuses), 5)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "hope_lightning_emperor")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        for payload in (standard[0].payload, simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertTrue(actor.get_skill("hope_lightning_emperor").can_use(battle, actor, payload)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_lightning_emperor"})
        self.settle(battle)
        self.assertEqual(actor.name, "电光皇。霍普")
        self.assertEqual(actor.normal_move_actions_per_turn(), int(actor.stat("speed")))
        self.assertTrue(battle.unit_passes_through_units(actor))
        self.assertEqual(sum(isinstance(status, HopeLightningMark) for status in actor.statuses), 0)
        self.assertTrue(actor.magic_immunity)

    def test_pass_through_is_chainable_and_heals_actual_damage(self):
        battle, actor, _, enemy = self.board()
        actor.mana_points = 10
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_ultimate"})
        self.settle(battle)
        actor.mana_points = 10
        for _ in range(5):
            battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                   "skill_code": "hope_flash"})
            self.settle(battle)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_lightning_emperor"})
        self.settle(battle)
        actor.max_health = 12
        actor.current_hp = 1
        enemy.current_hp = enemy.max_health = 20
        enemy.skills.append(PassiveProtectionSkill().bind(enemy))
        enemy.current_mana = 5
        battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                               "path": [{"x": 4, "y": 3}, {"x": 5, "y": 3}]})
        self.assertIsNotNone(battle.pending_chain)
        self.assertIn("电光皇穿人", battle.pending_chain.queued_action.display_name)
        self.settle(battle)
        self.assertLess(enemy.current_hp, 20)
        self.assertGreater(actor.current_hp, 1)


if __name__ == "__main__":
    unittest.main()
