"""Focused formal equal-pain effect and direct-cell target protocol."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R289EqualPain(unittest.TestCase):
    @staticmethod
    def ready_for_pain(battle, actor):
        next(trait for trait in actor.traits if type(trait).__name__ == "MeteorPainResetTrait").on_owner_turn_start(battle)

    @staticmethod
    def board(*, ally=False):
        left = ["excel_r289", "elite_soldier"] if ally else ["excel_r289"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(left, ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r289")
        friend = next((unit for unit in battle.player_units(1) if unit is not actor), None)
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        if friend is not None:
            friend.position = Position(3, 4)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id]
                                    + ([friend.unit_id] if friend else []))
        battle.start_current_turn()
        for unit in (actor, enemy, friend):
            if unit is not None:
                unit.max_health = 12
                unit.current_hp = 12
        return battle, actor, enemy, friend

    @staticmethod
    def settle(battle):
        for _ in range(12):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("痛分连锁未结束")

    def test_piercing_enemy_equalization_and_once_per_battle(self):
        battle, actor, enemy, _ = self.board()
        actor.current_hp, enemy.current_hp = 3, 11
        enemy.shields = 1
        self.ready_for_pain(battle, actor)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "meteor_equal_pain",
                               "target_unit_id": enemy.unit_id})
        self.settle(battle)
        self.assertEqual((actor.current_hp, enemy.current_hp, enemy.shields), (7, 7, 0))
        self.assertEqual(actor.get_skill("meteor_equal_pain").uses_this_battle, 0)
        self.assertFalse(actor.get_skill("meteor_equal_pain").can_use(battle, actor)[0])
        self.assertTrue(any(item["code"] == "excel_r289" for item in list_heroes()))

    def test_magic_immunity_and_dodge_prevent_both_changes(self):
        for defense in ("magic_immunity", "dodge_charges"):
            with self.subTest(defense=defense):
                battle, actor, enemy, _ = self.board()
                actor.current_hp, enemy.current_hp = 3, 11
                enemy.shields = 1
                self.ready_for_pain(battle, actor)
                setattr(enemy, defense, True if defense == "magic_immunity" else 1)
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": "meteor_equal_pain",
                                       "target_unit_id": enemy.unit_id})
                self.settle(battle)
                self.assertEqual((actor.current_hp, enemy.current_hp), (3, 11))
                self.assertEqual(enemy.shields, 1 if defense == "magic_immunity" else 0)

    def test_ally_target_uses_same_visible_unit_rule(self):
        battle, actor, _, friend = self.board(ally=True)
        actor.current_hp, friend.current_hp = 11, 3
        self.ready_for_pain(battle, actor)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "meteor_equal_pain",
                               "target_unit_id": friend.unit_id})
        self.settle(battle)
        self.assertEqual((actor.current_hp, friend.current_hp), (7, 7))

    def test_player_preview_and_three_ai_target_choices(self):
        battle, actor, enemy, _ = self.board()
        actor.current_hp, enemy.current_hp = 3, 11
        self.ready_for_pain(battle, actor)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "meteor_equal_pain")
        self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["target_unit_id"], enemy.unit_id)
            self.assertTrue(actor.get_skill("meteor_equal_pain").can_use(battle, actor, payload)[0])

    def test_per_cell_health_target_requires_declared_body_cell(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r289", "excel_r171")
        actor = next(iter(battle.player_units(1)))
        target = next(iter(battle.player_units(2)))
        actor.position, target.position = Position(3, 3), Position(4, 3)
        battle.configure_turn_order([actor.unit_id, target.unit_id])
        battle.start_current_turn()
        trait = next(component for component in target.iter_components()
                     if component.public_cell_health(battle) is not None)
        before = dict(trait.cell_hp)
        skill = actor.get_skill("meteor_equal_pain")
        self.assertIn(target.unit_id, skill.preview(battle, actor)["target_unit_ids"])
        self.assertFalse(skill.can_use(battle, actor, {"target_unit_id": target.unit_id})[0])
        cell = skill.preview(battle, actor)["selection"]["candidates"][0]["cells"][0]
        self.assertTrue(skill.can_use(battle, actor,
                                      {"target_unit_id": target.unit_id, **cell})[0])
        self.assertEqual(trait.cell_hp, before)


if __name__ == "__main__":
    unittest.main()
