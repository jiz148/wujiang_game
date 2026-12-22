"""R117 distinguishes a piercing status and two self buffs from direct damage."""

import unittest

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


class ReiStatusSkillTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle(width=10, height=10)
        self.rei = create_hero("excel_r117", 1)
        self.enemy = create_hero("elite_soldier", 2)
        self.battle.add_unit(self.rei, Position(2, 2))
        self.battle.add_unit(self.enemy, Position(4, 2))
        self.battle.configure_turn_order([self.rei.unit_id, self.enemy.unit_id])
        self.battle.start_battle()

    def test_no_damage_on_cast_and_only_gaze_breaks_a_shield(self):
        self.enemy.shields = 2
        hp = self.rei.current_hp, self.enemy.current_hp
        for code, recipient, status in (
            ("rei_killer_power", self.rei, "杀人鬼之力加速"),
            ("rei_murder_step", self.rei, "杀人微步"),
            ("rei_evil_gaze", self.enemy, "邪恶视线降速"),
        ):
            with self.subTest(code=code):
                skill = self.rei.get_skill(code)
                self.assertIn("没有伤害", skill.source_fragment)
                self.assertIn("没有伤害", skill.description)
                self.assertFalse(skill_declares_damage(skill))
                action = dict(type="skill", unit_id=self.rei.unit_id,
                              skill_code=code, target_unit_id=self.enemy.unit_id)
                queued = self.battle.build_queued_action(action)
                self.assertEqual(self.enemy.unit_id in queued.target_unit_ids, recipient is self.enemy)
                self.battle.perform_action(action)
                if recipient is self.rei:
                    self.assertIsNone(self.battle.pending_chain)
                while self.battle.pending_chain:
                    self.battle.perform_action({"type": "chain_skip"})
                self.assertTrue(recipient.has_status(status))
                self.assertEqual((self.rei.current_hp, self.enemy.current_hp), hp)
                self.assertEqual(self.enemy.total_shields(), 1 if recipient is self.enemy else 2)
        self.assertTrue(skill_declares_damage(self.rei.get_skill("rei_whirl")))
        self.assertTrue(skill_declares_damage(self.rei.get_skill("rending")))

    def test_gaze_ai_skips_non_damage_immunity(self):
        king = create_hero("excel_r377", 2)
        self.battle.add_unit(king, Position(7, 2))
        king.base_stats.speed = 4
        self.assertTrue(king.skill_non_damage_effects_blocked())
        skill = self.rei.get_skill("rei_evil_gaze")
        self.assertFalse(skill.ai_effective_enemy_impact(
            self.battle, self.rei, {"target_unit_id": king.unit_id}))
        self.assertTrue(skill.ai_effective_enemy_impact(
            self.battle, self.rei, {"target_unit_id": self.enemy.unit_id}))
