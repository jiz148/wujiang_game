"""R296 confirmed end-turn passive; unanswered magnetic-wall skills stay hidden."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.scrap_collector_r296 import (
    MagneticMoveSkill, MagneticWall, MagneticWallAttackBreak, MagneticWallDamageGuard,
    ScrapCollectorEndTurnAura,
)
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R296ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r296", "elite_soldier"], ["excel_r031"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r296")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(3, 4), Position(4, 3)
        enemy.max_health = enemy.current_hp = 20
        ally.max_health = ally.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_exact_hidden_kit_and_common_protection(self):
        actor = create_hero("excel_r296", 1)
        self.assertEqual(["protection", "scrap_magnetic_wall", "scrap_magnetic_move", "scrap_force",
                          "scrap_magnetic_shield", "scrap_magnetic_chain", "scrap_magnetic_knock"],
                         [skill.code for skill in actor.skills])
        self.assertTrue(any(isinstance(item, ScrapCollectorEndTurnAura)
                            for item in actor.traits))
        self.assertTrue(any(isinstance(item, MagneticWallDamageGuard)
                            for item in actor.traits))
        self.assertTrue(any(isinstance(item, MagneticWallAttackBreak)
                            for item in actor.traits))
        self.assertTrue(any(item["code"] == "excel_r296" for item in list_heroes()))

    def test_ally_and_enemy_turn_ends_hit_only_adjacent_enemy(self):
        battle, actor, ally, enemy = self.board()
        battle.perform_action({"type": "end_turn"})
        self.assertIsNotNone(battle.pending_chain)
        self.settle(battle)
        damage = battle.damage_rule.calculate_damage(1, enemy.stat("defense"))
        self.assertEqual(20 - damage, enemy.current_hp)
        self.assertEqual(20, ally.current_hp)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertEqual(20 - 2 * damage, enemy.current_hp)

    @staticmethod
    def add_wall(battle, actor, position=Position(7, 6)):
        wall = MagneticWall(actor.player_id)
        battle.summon_unit(wall, position, summoner=actor)
        return wall

    def test_magnetic_wall_has_exact_stats_terrain_and_no_actions(self):
        battle, actor, _, _ = self.board()
        wall = self.add_wall(battle, actor)
        self.assertEqual((0, 5, 0, 1),
                         tuple(wall.stat(name) for name in
                               ("attack", "defense", "speed", "attack_range")))
        self.assertTrue(wall.is_terrain and wall.standable_terrain)
        self.assertFalse(wall.can_take_turn_actions(battle))
        self.assertFalse(battle.terrain_step_allowed(actor, Position(6, 6), wall.position))
        self.assertTrue(battle.can_place_unit(actor, wall.position, ignore=actor, mover=actor))

    def test_wall_neighborhood_blocks_only_non_attack_non_skill_damage(self):
        battle, actor, _, enemy = self.board()
        actor.max_health = actor.current_hp = 20
        wall = self.add_wall(battle, actor, Position(4, 4))
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=2, is_skill=False,
                                            action_name="环境伤", tags={"hazard"}))
        self.assertEqual(20, actor.current_hp)
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=2, is_skill=False,
                                            action_name="普攻", tags={"attack"}))
        self.assertEqual(18, actor.current_hp)
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=2, is_skill=True,
                                            action_name="技能", tags={"skill"}))
        self.assertEqual(16, actor.current_hp)
        wall.position = Position(7, 7)
        battle.resolve_damage(DamageContext(source=enemy, target=actor, attack_power=0,
                                            raw_damage=2, is_skill=False,
                                            action_name="环境伤", tags={"hazard"}))
        self.assertEqual(14, actor.current_hp)

    def test_any_basic_attack_directly_breaks_magnetic_wall(self):
        battle, actor, _, enemy = self.board()
        alien_wall = MagneticWall(enemy.player_id)
        battle.summon_unit(alien_wall, Position(4, 4), summoner=enemy)
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": alien_wall.unit_id})
        self.settle(battle)
        self.assertTrue(alien_wall.alive)
        enemy.position = Position(7, 5)
        wall = self.add_wall(battle, actor)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                               "target_unit_id": wall.unit_id})
        self.settle(battle)
        self.assertFalse(wall.alive)
        self.assertNotIn(wall.unit_id, battle.units)

    def test_magnetic_move_player_and_three_ai_choose_real_wall_landing(self):
        battle, actor, _, enemy = self.board()
        enemy.position = Position(9, 7)
        wall = self.add_wall(battle, actor)
        skill = actor.get_skill("scrap_magnetic_move")
        self.assertIsInstance(skill, MagneticMoveSkill)
        snapshot = battle.action_snapshot_for(actor)
        action = next(item for item in snapshot["actions"] if item["code"] == skill.code)
        cells = {Position(**cell) for cell in action["preview"]["cells"]}
        self.assertEqual(set(skill.destinations(battle, actor)), cells)
        self.assertNotIn(wall.position, cells)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertIn(Position(payload["x"], payload["y"]), cells)
            battle.build_queued_action(payload)
        destination = Position(8, 6)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": destination.x, "y": destination.y})
        self.settle(battle)
        self.assertEqual(destination, actor.position)
        self.assertEqual(1, skill.uses_this_turn)
        self.assertFalse(skill.can_use(battle, actor, {})[0])

    def test_magnetic_move_ai_does_not_score_hidden_enemy_position(self):
        battle, actor, _, enemy = self.board()
        self.add_wall(battle, actor)
        skill = actor.get_skill("scrap_magnetic_move")
        payload = {"type": "skill", "unit_id": actor.unit_id,
                   "skill_code": skill.code, "x": 8, "y": 6}
        with mock.patch.object(battle, "unit_can_be_selected", return_value=(False, "隐身")):
            enemy.position = Position(9, 7)
            near_score = skill.ai_payload_value(battle, actor, payload)
            enemy.position = Position(4, 3)
            far_score = skill.ai_payload_value(battle, actor, payload)
        self.assertEqual(near_score, far_score)

    def test_magnetic_move_enemy_turn_chain_and_invalid_wall(self):
        battle, actor, _, enemy = self.board()
        wall = self.add_wall(battle, actor)
        skill = actor.get_skill("scrap_magnetic_move")
        alien_wall = MagneticWall(enemy.player_id)
        battle.summon_unit(alien_wall, Position(9, 9), summoner=enemy)
        self.assertNotIn(Position(9, 8), skill.destinations(battle, actor))
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertEqual(enemy.unit_id, battle.active_turn_unit_id)
        battle.perform_action({"type": "attack", "unit_id": enemy.unit_id,
                               "target_unit_id": actor.unit_id})
        self.assertIsNotNone(battle.pending_chain)
        destination = Position(8, 6)
        self.assertIn(destination, skill.destinations(battle, actor))
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": skill.code, "x": destination.x, "y": destination.y})
        self.settle(battle)
        self.assertEqual(destination, actor.position)
        self.assertEqual(1, skill.uses_this_turn)
        wall.alive = False
        wall.current_hp = 0
        self.assertFalse(skill.destinations(battle, actor))

    def test_magnetic_move_is_available_between_actions_on_enemy_turn(self):
        battle, actor, _, _ = self.board()
        self.add_wall(battle, actor)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        snapshot = battle.action_snapshot_for(actor)
        action = next(item for item in snapshot["actions"]
                      if item["code"] == "scrap_magnetic_move")
        self.assertTrue(action["available"])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "scrap_magnetic_move", "x": 8, "y": 6})
        self.settle(battle)
        self.assertEqual(Position(8, 6), actor.position)

    def test_target_relocation_during_chain_makes_effect_miss(self):
        battle, _, _, enemy = self.board()
        battle.perform_action({"type": "end_turn"})
        self.assertIsNotNone(battle.pending_chain)
        enemy.position = Position(9, 9)
        self.settle(battle)
        self.assertEqual(20, enemy.current_hp)

    def test_magic_immunity_and_shield_still_defend(self):
        battle, actor, _, enemy = self.board()
        aura = next(item for item in actor.traits if isinstance(item, ScrapCollectorEndTurnAura))
        enemy.magic_immunity = True
        aura.on_any_turn_end(battle, actor.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual(20, enemy.current_hp)
        enemy.magic_immunity = False
        enemy.shields = 1
        aura.on_any_turn_end(battle, actor.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual((enemy.current_hp, enemy.shields), (20, 0))
        aura.on_any_turn_end(battle, actor.player_id)
        battle.advance_followup_actions()
        self.settle(battle)
        self.assertEqual(20 - battle.damage_rule.calculate_damage(1, enemy.stat("defense")), enemy.current_hp)


if __name__ == "__main__":
    unittest.main()
