"""R289 original arc attack and refresh rules."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, Skill
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_attack_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _attack_payload as simple_attack
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _attack as tendency_attack
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class _UsedUltimate(Skill):
    is_ultimate = True

    def __init__(self):
        super().__init__("fixture_ultimate", "验证大招", "已使用的其他大招。",
                         max_uses_per_battle=1, target_mode="self")

    def execute(self, battle, actor, payload):
        pass


class R289ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(two_enemies=False):
        team2 = ["elite_soldier", "elite_soldier"] if two_enemies else "elite_soldier"
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r289"], team2)
        actor = next(iter(battle.player_units(1)))
        enemies = list(battle.player_units(2))
        actor.position = Position(3, 3)
        enemies[0].position = Position(3, 2)
        if two_enemies:
            enemies[1].position = Position(4, 2)
        battle.configure_turn_order([actor.unit_id] + [enemy.unit_id for enemy in enemies])
        battle.start_current_turn()
        actor.max_health = actor.current_hp = 12
        for enemy in enemies:
            enemy.max_health = enemy.current_hp = 12
        return battle, actor, enemies

    def test_exact_kit_is_public_after_completion(self):
        actor = create_hero("excel_r289", 1)
        self.assertIn("meteor_refresh", actor.skill_map())
        self.assertIn("meteor_equal_pain", actor.skill_map())
        self.assertTrue(any(type(trait).__name__ == "MeteorArcAttackTrait" for trait in actor.traits))
        self.assertTrue(any(skill.name == "剑术。契约" for skill in actor.skills))
        self.assertTrue(any(skill.name == "秘剑。燕反" for skill in actor.skills))
        self.assertTrue(any(entry["code"] == "excel_r289" for entry in list_heroes()))

    def test_arc_preview_and_formal_area_attack(self):
        battle, actor, enemies = self.board(two_enemies=True)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "attack")
        self.assertEqual(action["preview"]["selection"]["mode"], "choice_pattern")
        self.assertTrue(all(enemy.unit_id in action["preview"]["target_unit_ids"] for enemy in enemies))
        before = [enemy.current_hp for enemy in enemies]
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemies[0].unit_id, "choice_code": "up",
                               "x": 3, "y": 2})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertTrue(all(enemy.current_hp < hp for enemy, hp in zip(enemies, before)))

    def test_refresh_formal_resources_and_other_ultimate(self):
        battle, actor, _ = self.board()
        other = _UsedUltimate().bind(actor)
        other.uses_this_battle = 1
        other.cooldown_remaining = 2
        actor.skills.append(other)
        pain = actor.get_skill("meteor_equal_pain")
        pain.uses_this_battle = 1
        actor.current_hp = 5
        actor.current_mana = 1
        skill = actor.get_skill("meteor_refresh")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.assertEqual(actor.current_hp, actor.max_health)
        self.assertEqual(actor.current_mana, actor.max_mana())
        self.assertEqual((other.uses_this_battle, other.cooldown_remaining), (0, 0))
        self.assertEqual(pain.uses_this_battle, 0)
        self.assertEqual(skill.uses_this_battle, 1)
        self.assertFalse(skill.can_use(battle, actor)[0])

    def test_player_preview_and_three_ai_routes_for_refresh(self):
        battle, actor, _ = self.board()
        actor.current_hp = 3
        skill = actor.get_skill("meteor_refresh")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertFalse(action["preview"]["requires_target"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["skill_code"], skill.code)
        actor.current_hp = actor.max_health
        self.assertLess(skill.ai_payload_value(battle, actor, {}), 0)

    def test_simple_and_tendency_arc_direction_cover_both_targets(self):
        battle, actor, enemies = self.board(two_enemies=True)
        trait = next(trait for trait in actor.traits if type(trait).__name__ == "MeteorArcAttackTrait")
        snapshot = battle.action_snapshot_for(actor)
        action = next(item for item in snapshot["actions"] if item.get("code") == "attack")
        standard = build_attack_candidates(battle, actor, action, difficulty_profile("standard"))
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_attack(battle, actor, snapshot),
                        tendency_attack(battle, actor, snapshot)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["choice_code"], "up")
        self.assertTrue(all(trait.valid_target_cells(battle, actor, enemy, "up") for enemy in enemies))


if __name__ == "__main__":
    unittest.main()
