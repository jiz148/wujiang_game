"""R175 source-confirmed form effects without presuming the disputed new name."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.registry import create_battle, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R175ConfirmedForm(unittest.TestCase):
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
        actor.mana_points = 10
        enemy.max_health = enemy.current_hp = 12
        ally.max_health = ally.current_hp = 12
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        for _ in range(12):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R175 form or attack chain did not settle")

    def test_cost_stats_immunity_and_stable_name(self):
        battle, actor, _, enemy = self.board()
        skill = actor.get_skill("hope_ultimate")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.settle(battle)
        self.assertEqual(actor.mana_points, 0)
        self.assertEqual([actor.stat(stat) for stat in ("attack", "defense", "speed")],
                         [5, 5, 6])
        self.assertTrue(actor.magic_immunity)
        old_hp = actor.current_hp
        damage = battle.resolve_damage(DamageContext(
            source=enemy, target=actor, attack_power=9, is_skill=True,
            action_name="验证魔免", tags={"skill"}))
        self.assertTrue(damage.cancelled)
        self.assertEqual(actor.current_hp, old_hp)
        self.assertEqual(actor.name, "希望皇。究极霍普")
        self.assertEqual(skill.uses_this_battle, 1)
        self.assertFalse(skill.can_use(battle, actor)[0])
        self.assertTrue(any(item["code"] == "excel_r175" for item in list_heroes()))

    def test_ring_attack_avoids_ally_and_life_steals(self):
        battle, actor, ally, enemy = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_ultimate"})
        self.settle(battle)
        actor.current_hp = 0.5
        attack = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "attack")
        self.assertIn(enemy.unit_id, attack["preview"]["target_unit_ids"])
        self.assertNotIn(ally.unit_id, attack["preview"]["target_unit_ids"])
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id, "x": 4, "y": 3})
        self.settle(battle)
        self.assertLess(enemy.current_hp, 12)
        self.assertEqual(ally.current_hp, 12)
        self.assertGreater(actor.current_hp, 0.5)

    def test_natural_mana_and_status_removal(self):
        battle, actor, _, _ = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "hope_ultimate"})
        self.settle(battle)
        actor.current_mana = 2
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
        self.assertEqual(actor.current_mana, 3)
        form = actor.get_status("究级霍普形态")
        actor.remove_status(form, battle)
        self.assertEqual([actor.stat(stat) for stat in ("attack", "defense", "speed")],
                         [3, 3, 4])
        self.assertFalse(actor.magic_immunity)

    def test_player_preview_and_three_ai_routes(self):
        battle, actor, _, _ = self.board()
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "hope_ultimate")
        self.assertFalse(action["preview"]["requires_target"])
        self.assertIn(actor.unit_id, action["preview"]["target_unit_ids"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["skill_code"], "hope_ultimate")
            self.assertTrue(actor.get_skill("hope_ultimate").can_use(battle, actor, payload)[0])
        actor.mana_points = 9
        self.assertFalse(actor.get_skill("hope_ultimate").can_use(battle, actor)[0])


if __name__ == "__main__":
    unittest.main()
