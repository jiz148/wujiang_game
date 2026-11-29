"""R296 answered adjacent wall placement and all AI selection routes."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.heroes.scrap_collector_r296 import MagneticWall, own_magnetic_walls
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R296WallAnswered(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r296", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(7, 3)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, actor, enemy

    def test_formal_wall_summon_and_next_turn_second_wall(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("scrap_magnetic_wall")
        self.assertIn(Position(4, 3), skill.destinations(battle, actor))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 4, "y": 3})
        self.assertEqual([Position(4, 3)], [wall.position
                                            for wall in own_magnetic_walls(battle, actor)])
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": 3, "y": 4})
        self.assertEqual(2, len(own_magnetic_walls(battle, actor)))

    def test_player_preview_and_three_ai_routes_are_legal(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("scrap_magnetic_wall")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertEqual({Position(**cell) for cell in action["preview"]["cells"]},
                         set(skill.destinations(battle, actor)))
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
                battle.build_queued_action(payload)

    def test_shield_activates_only_in_next_global_turn_and_is_consumed_once(self):
        battle, actor, enemy = self.board()
        actor.max_health = actor.current_hp = 10
        wall = MagneticWall(actor.player_id)
        battle.summon_unit(wall, Position(4, 3), summoner=actor)
        skill = actor.get_skill("scrap_magnetic_shield")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": wall.unit_id})
        self.assertFalse(wall.alive)
        self.assertIsNotNone(actor.get_status("磁力护罩"))
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=1, is_skill=False, action_name="提前伤害"))
        self.assertEqual(actor.current_hp, 9)
        battle.perform_action({"type": "end_turn"})
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=2, is_skill=True, action_name="受护伤害"))
        self.assertEqual(actor.current_hp, 9)
        self.assertIsNone(actor.get_status("磁力护罩"))
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=2, is_skill=True, action_name="后续伤害"))
        self.assertEqual(actor.current_hp, 7)

    def test_shield_player_preview_and_three_ai_legal_targets(self):
        battle, actor, enemy = self.board()
        wall = MagneticWall(actor.player_id)
        battle.summon_unit(wall, Position(4, 3), summoner=actor)
        skill = actor.get_skill("scrap_magnetic_shield")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertEqual(action["preview"]["target_unit_ids"], [wall.unit_id])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertEqual(payload["target_unit_id"], wall.unit_id)
                battle.build_queued_action(payload)

    def test_chain_nearest_nonterrain_unit_and_clear_straight_path(self):
        battle, actor, enemy = self.board()
        chain = actor.get_skill("scrap_magnetic_chain")
        target_cells = chain.landings(battle, actor, enemy)
        self.assertIn(Position(6, 3), target_cells)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": chain.code, "target_unit_id": enemy.unit_id,
                               "x": 6, "y": 3})
        self.assertEqual(actor.position, Position(6, 3))
        self.assertEqual(chain.uses_this_turn, 1)
        wall = MagneticWall(actor.player_id)
        battle.summon_unit(wall, Position(6, 2), summoner=actor)
        self.assertNotIn(wall, chain.nearest_targets(battle, actor))

    def test_chain_preview_and_three_ai_choose_legal_target_and_landing(self):
        battle, actor, enemy = self.board()
        actor.max_health = actor.current_hp = 10
        chain = actor.get_skill("scrap_magnetic_chain")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == chain.code)
        self.assertEqual(action["preview"]["selection"]["mode"], "unit_cell")
        self.assertEqual(action["preview"]["target_unit_ids"], [enemy.unit_id])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(chain.can_use(battle, actor, payload)[0])
                battle.build_queued_action(payload)

    def test_force_front_region_summons_remote_wall_and_enters_cooldown(self):
        battle, actor, enemy = self.board()
        force = actor.get_skill("scrap_force")
        self.assertIn(Position(6, 4), force.destinations(battle, actor))
        self.assertNotIn(actor.position, force.destinations(battle, actor))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": force.code, "x": 6, "y": 4})
        self.assertIn(Position(6, 4), [wall.position
                                       for wall in own_magnetic_walls(battle, actor)])
        self.assertEqual(force.cooldown_remaining, 2)

    def test_force_player_preview_and_three_ai_legal_remote_placement(self):
        battle, actor, enemy = self.board()
        force = actor.get_skill("scrap_force")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == force.code)
        self.assertIn(Position(6, 4).to_dict(), action["preview"]["cells"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(force.can_use(battle, actor, payload)[0])
                battle.build_queued_action(payload)

    def test_knock_moves_wall_until_collision_then_queues_chainable_damage(self):
        battle, actor, enemy = self.board()
        enemy.max_health = enemy.current_hp = 20
        enemy.base_stats.defense = 0
        wall = MagneticWall(actor.player_id)
        battle.summon_unit(wall, Position(4, 3), summoner=actor)
        skill = actor.get_skill("scrap_magnetic_knock")
        before_wall_hp = wall.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "target_unit_id": wall.unit_id})
        self.assertEqual(wall.position, Position(6, 3))
        self.assertEqual(wall.current_hp, before_wall_hp)
        self.assertIsNotNone(battle.pending_chain)
        for _ in range(16):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        self.assertLess(enemy.current_hp, 20)

    def test_knock_preview_and_three_ai_choose_profitable_wall(self):
        battle, actor, enemy = self.board()
        enemy.base_stats.defense = 0
        wall = MagneticWall(actor.player_id)
        battle.summon_unit(wall, Position(4, 3), summoner=actor)
        skill = actor.get_skill("scrap_magnetic_knock")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertEqual(action["preview"]["target_unit_ids"], [wall.unit_id])
        self.assertIn(Position(6, 3).to_dict(), action["preview"]["secondary_cells"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertEqual(payload["target_unit_id"], wall.unit_id)
                battle.build_queued_action(payload)


if __name__ == "__main__":
    unittest.main()
