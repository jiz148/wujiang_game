"""R267/R276/R287 provisional 飞越 follows the accepted R288 source-name precedent."""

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


class HiddenSourceFlyover(unittest.TestCase):
    def test_player_three_ai_and_real_flight_for_each_source_name(self):
        public = {entry["code"] for entry in list_heroes()}
        for code in ("excel_r267", "excel_r276", "excel_r287"):
            with self.subTest(code=code):
                self.assertNotIn(code, public)
                with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units",
                                return_value=1):
                    battle = create_battle([code], ["elite_soldier"])
                actor = next(iter(battle.player_units(1)))
                enemy = next(iter(battle.player_units(2)))
                actor.position, enemy.position = Position(3, 3), Position(7, 3)
                battle.configure_turn_order([actor.unit_id, enemy.unit_id])
                battle.start_current_turn()
                skill = actor.get_skill("fly_leap")
                self.assertEqual(("飞越", 1, 1, 3),
                                 (skill.name, skill.mana_cost,
                                  skill.max_uses_per_turn, skill.exact_distance))
                action = next(entry for entry in battle.action_snapshot_for(actor)["actions"]
                              if entry["code"] == skill.code)
                self.assertTrue(action["available"])
                self.assertIn({"x": 6, "y": 3}, action["preview"]["cells"])
                standard = build_skill_candidates(battle, actor, action,
                                                  difficulty_profile("standard"),
                                                  instant_only=False)
                choices = [candidate.payload for candidate in standard]
                choices.extend((simple_skill(battle, actor, action),
                                tendency_skill(battle, actor, action)))
                self.assertTrue(standard)
                for choice in choices:
                    self.assertIsNotNone(choice)
                    self.assertTrue(skill.can_use(battle, actor, choice)[0])
                before_mana = actor.current_mana
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": skill.code, "x": 6, "y": 3})
                while battle.pending_chain is not None:
                    battle.perform_action({"type": "chain_skip"})
                self.assertEqual(Position(6, 3), actor.position)
                self.assertEqual(before_mana - 1, actor.current_mana)
                self.assertFalse(skill.can_use(battle, actor, {})[0])


if __name__ == "__main__":
    unittest.main()
