"""R199's two piercing controls and their immunity boundary."""

import unittest
from unittest.mock import patch

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview
from wujiang.tactical.rooms.tendency.decide import _skill_payload
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


class ProudOgreControlTests(unittest.TestCase):
    controls = (("ogre_eye", "食人魔魔眼封技"), ("ogre_tripwire", "绊马索禁移"))

    @staticmethod
    def board(target_code):
        battle = Battle(width=9, height=9)
        ogre, target = create_hero("excel_r199", 1), create_hero(target_code, 2)
        battle.add_unit(ogre, Position(3, 3))
        battle.add_unit(target, Position(4, 3))
        battle.configure_turn_order([ogre.unit_id, target.unit_id])
        battle.start_battle()
        target.shields = 1
        return battle, ogre, target

    def test_piercing_controls_never_start_damage_resolution(self):
        for code, status in self.controls:
            with self.subTest(code=code):
                battle, ogre, target = self.board("bard")
                skill = ogre.get_skill(code)
                self.assertIn("没有伤害", skill.source_fragment)
                self.assertIn("没有伤害", skill.description)
                self.assertFalse(skill_declares_damage(skill))
                before = target.current_hp
                with patch.object(battle, "resolve_damage", wraps=battle.resolve_damage) as damage:
                    battle.perform_action({"type": "skill", "skill_code": code, "unit_id": ogre.unit_id,
                                           "target_unit_id": target.unit_id})
                    while battle.pending_chain is not None:
                        battle.perform_action({"type": "chain_skip"})
                damage.assert_not_called()
                self.assertEqual((target.current_hp, target.total_shields()), (before, 0))
                self.assertTrue(target.has_status(status))

    def test_all_ai_paths_reject_immunity_to_non_damage_skill_effects(self):
        for target_code, useful in (("excel_r377", False), ("bard", True)):
            battle, ogre, target = self.board(target_code)
            self.assertEqual(target.skill_non_damage_effects_blocked(), not useful)
            for code, _ in self.controls:
                with self.subTest(code=code, target=target.name):
                    action = battle.skill_action_entry(ogre, ogre.get_skill(code))
                    candidates = build_skill_candidates(battle, ogre, action, difficulty_profile("standard"),
                                                        instant_only=False)
                    self.assertEqual(any(candidate.score > 0 for candidate in candidates), useful)
                    self.assertEqual(bool(_skill_from_preview(battle, ogre, action)), useful)
                    self.assertEqual(bool(_skill_payload(battle, ogre, action)), useful)
