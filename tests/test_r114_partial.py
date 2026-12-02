"""R114 confirmed movement, injury charge and partial dragon form."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import ActionError, DamageContext, Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_move_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _move_payload as simple_move
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _move as tendency_move
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R114ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r114", "excel_r031")
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(8, 8)
        return battle, actor, enemy

    @staticmethod
    def settle(battle):
        for _ in range(24):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R114 飞龙后效连锁超过24个选择")

    def dragon_board(self):
        battle, actor, enemy = self.board()
        actor.position = Position(2, 2)
        actor.mana_points = 5
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "star_cosmic_dragon"})
        enemy.position = Position(4, 3)
        enemy.max_health = enemy.current_hp = 20
        return battle, actor, enemy

    def test_exact_kit_is_public(self):
        actor = create_hero("excel_r114", 1)
        self.assertEqual([skill.code for skill in actor.skills],
                         ["star_meteor", "shensu", "star_step", "protection",
                          "star_cosmic_dragon", "star_phantom_dragon"])
        self.assertEqual([type(trait).__name__ for trait in actor.traits],
                         ["BlockCounterTrait", "StarInjuryTrait"])
        self.assertTrue(any(entry["code"] == "excel_r114" for entry in list_heroes()))

    def test_star_step_gives_two_real_moves_then_expires(self):
        battle, actor, enemy = self.board()
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 4, "y": 3})
        self.assertEqual(actor.normal_move_actions_used, 1)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "star_step"})
        self.assertEqual(actor.normal_move_actions_per_turn(), 2)
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 5, "y": 3})
        self.assertEqual(actor.normal_move_actions_used, 2)
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(actor.normal_move_actions_per_turn(), 1)
        self.assertFalse(actor.has_status("星辰步"))

    def test_only_real_damage_inside_current_seven_square_charges_points(self):
        battle, actor, enemy = self.board()
        enemy.max_health = enemy.current_hp = 10
        battle.resolve_damage(DamageContext(source=actor, target=enemy,
                                            attack_power=8, is_skill=True,
                                            action_name="远处命中"))
        self.assertEqual(actor.mana_points, 0)
        enemy.position = Position(5, 3)
        enemy.shields = 1
        battle.resolve_damage(DamageContext(source=actor, target=enemy,
                                            attack_power=8, is_skill=True,
                                            action_name="护盾拦截"))
        self.assertEqual(actor.mana_points, 0)
        battle.resolve_damage(DamageContext(source=actor, target=enemy,
                                            attack_power=8, is_skill=True,
                                            action_name="近处命中"))
        self.assertEqual(actor.mana_points, 1)
        actor.max_health = actor.current_hp = 10
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            attack_power=8, is_skill=True,
                                            action_name="本人受伤"))
        self.assertEqual(actor.mana_points, 2)
        ally = create_hero("elite_soldier", 1)
        ally.max_health = ally.current_hp = 10
        battle.add_unit(ally, Position(4, 4))
        battle.resolve_damage(DamageContext(source=enemy, target=ally,
                                            attack_power=8, is_skill=True,
                                            action_name="友方受伤"))
        self.assertEqual(actor.mana_points, 3)

    def test_star_step_refuses_two_owner_turns_then_can_be_cast_again(self):
        battle, actor, _ = self.board()
        cast = dict(type='skill', unit_id=actor.unit_id, skill_code='star_step')
        skill = actor.get_skill('star_step')
        battle.perform_action(cast)
        for remaining in (2, 1):
            battle.perform_action({'type': 'end_turn'})
            self.assertEqual(skill.cooldown_remaining, remaining)
            battle.perform_action({'type': 'end_turn'})
            self.assertIs(battle.current_turn_unit(), actor)
            self.assertEqual(skill.cooldown_remaining, remaining)
            with self.assertRaises(ActionError):
                battle.perform_action(cast)
        battle.perform_action({'type': 'end_turn'})
        battle.perform_action({'type': 'end_turn'})
        self.assertEqual(skill.cooldown_remaining, 0)
        battle.perform_action(cast)
        self.assertEqual(skill.cooldown_remaining, 3)
        self.assertEqual(actor.normal_move_actions_per_turn(), 2)

    def test_player_and_three_ai_routes_choose_star_step(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("star_step")
        self.assertFalse(skill.preview(battle, actor)["requires_target"])
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "x": 4, "y": 3})
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["skill_code"], skill.code)

    def test_dragon_form_prepays_points_and_replaces_stats_body_and_traits(self):
        battle, actor, enemy = self.board()
        actor.mana_points = 5
        actor.current_mana = 4
        skill = actor.get_skill("star_cosmic_dragon")
        self.assertTrue(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.assertEqual(actor.mana_points, 0)
        self.assertTrue(actor.has_status("宇宙飞龙。星辰"))
        self.assertEqual(tuple(actor.stat(stat) for stat in
                               ("attack", "defense", "speed", "attack_range", "mana")),
                         (4, 5, 8, 3, 0))
        self.assertEqual(actor.current_mana, 0)
        self.assertEqual(set(battle.unit_cells(actor)),
                         {Position(3, 3), Position(4, 3), Position(3, 4), Position(4, 4)})
        self.assertTrue(actor.has_flying)
        self.assertTrue(actor.ignore_units_while_moving)
        self.assertTrue(actor.innate_traits_suppressed())
        self.assertFalse(any(component.name == "可格挡反击"
                             for component in actor.iter_components()))
        enemy.position = Position(5, 3)
        enemy.max_health = enemy.current_hp = 10
        battle.resolve_damage(DamageContext(source=actor, target=enemy,
                                            attack_power=8, is_skill=True,
                                            action_name="飞龙形态附近伤害"))
        self.assertEqual(actor.mana_points, 0)

    def test_dragon_requires_empty_new_body_cells_and_sufficient_points(self):
        battle, actor, enemy = self.board()
        skill = actor.get_skill("star_cosmic_dragon")
        self.assertFalse(skill.can_use(battle, actor)[0])
        actor.mana_points = 5
        enemy.position = Position(4, 3)
        self.assertFalse(skill.can_use(battle, actor)[0])
        enemy.position = Position(8, 8)
        self.assertTrue(skill.can_use(battle, actor)[0])

    def test_dragon_form_removal_restores_body_and_flight_state(self):
        battle, actor, _ = self.board()
        actor.mana_points = 5
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "star_cosmic_dragon"})
        actor.remove_status(actor.get_status("宇宙飞龙。星辰"), battle)
        self.assertEqual(battle.unit_cells(actor), [Position(3, 3)])
        self.assertFalse(actor.has_flying)
        self.assertFalse(actor.ignore_units_while_moving)
        self.assertFalse(actor.innate_traits_suppressed())
        self.assertEqual(actor.stat("defense"), 3)

    def test_dragon_player_and_three_ai_routes_offer_one_legal_form(self):
        battle, actor, enemy = self.board()
        actor.mana_points = 5
        skill = actor.get_skill("star_cosmic_dragon")
        self.assertFalse(skill.preview(battle, actor)["requires_target"])
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["skill_code"], skill.code)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_dragon_crossing_opens_chain_then_damage_and_next_turn_seal(self):
        battle, actor, enemy = self.dragon_board()
        path = [Position(3, 2), Position(4, 2), Position(5, 2)]
        payload = {"type": "move", "unit_id": actor.unit_id, "x": 5, "y": 2,
                   "path": [cell.to_dict() for cell in path]}
        battle.perform_action(payload)
        self.assertEqual(battle.active_turn_unit_id, actor.unit_id)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.queued_action.action_type, "skill_effect")
        self.assertEqual(enemy.current_hp, 20)
        self.assertFalse(enemy.has_status("宇宙飞龙封技"))
        self.settle(battle)
        self.assertLess(enemy.current_hp, 20)
        status = enemy.get_status("宇宙飞龙封技")
        self.assertIsNotNone(status)
        self.assertFalse(status.active)
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(battle.active_turn_unit_id, enemy.unit_id)
        self.assertTrue(status.active)
        allowed, reason = enemy.get_skill("natsume_wind_word").can_use(battle, enemy)
        self.assertFalse(allowed)
        self.assertIn("封技", reason)
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(enemy.has_status("宇宙飞龙封技"))

    def test_dragon_crossing_pierces_after_damage_shield_and_magic_immunity_blocks(self):
        battle, actor, enemy = self.dragon_board()
        enemy.shields = 2
        payload = {"type": "move", "unit_id": actor.unit_id, "x": 5, "y": 2,
                   "path": [{"x": x, "y": 2} for x in (3, 4, 5)]}
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 20)
        self.assertEqual(enemy.total_shields(), 0)
        self.assertTrue(enemy.has_status("宇宙飞龙封技"))

        battle, actor, enemy = self.dragon_board()
        enemy.magic_immunity = True
        enemy.shields = 1
        battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                               "x": 5, "y": 2,
                               "path": [{"x": x, "y": 2} for x in (3, 4, 5)]})
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 20)
        self.assertEqual(enemy.total_shields(), 1)
        self.assertFalse(enemy.has_status("宇宙飞龙封技"))

    def test_dragon_crossing_counts_reentry_but_not_contiguous_body_cells(self):
        battle, actor, enemy = self.dragon_board()
        expected = battle.damage_rule.calculate_damage(4, enemy.stat("defense"))
        route = (3, 4, 5, 4, 3, 4, 5)
        battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                               "x": 5, "y": 2,
                               "path": [{"x": x, "y": 2} for x in route]})
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 20 - 2 * expected)
        self.assertEqual(sum("下个本人回合不能使用主动技能" in line for line in battle.logs), 2)

    def test_dragon_crossing_rechecks_reacted_target_and_does_not_hit_entrant(self):
        battle, actor, enemy = self.dragon_board()
        battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                               "x": 5, "y": 2,
                               "path": [{"x": x, "y": 2} for x in (3, 4, 5)]})
        self.assertIsNotNone(battle.pending_chain)
        enemy.position = Position(8, 8)
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 20)
        self.assertFalse(enemy.has_status("宇宙飞龙封技"))

    def test_dragon_crossing_hurts_ally_without_enemy_only_seal(self):
        battle, actor, enemy = self.dragon_board()
        ally = create_hero("elite_soldier", 1)
        ally.max_health = ally.current_hp = 20
        enemy.position = Position(8, 8)
        battle.add_unit(ally, Position(4, 3))
        battle.perform_action({"type": "move", "unit_id": actor.unit_id,
                               "x": 5, "y": 2,
                               "path": [{"x": x, "y": 2} for x in (3, 4, 5)]})
        self.settle(battle)
        self.assertLess(ally.current_hp, 20)
        self.assertFalse(ally.has_status("宇宙飞龙封技"))

    def test_dragon_move_routes_player_and_three_ai_have_legal_visible_crossing(self):
        battle, actor, enemy = self.dragon_board()
        snapshot = battle.action_snapshot_for(actor)
        action = next(item for item in snapshot["actions"] if item.get("kind") == "move")
        standard = build_move_candidates(battle, actor, action, difficulty_profile("standard"))
        routed = [item.payload for item in standard if item.payload.get("path")]
        self.assertTrue(routed)
        simple = simple_move(battle, actor, snapshot)
        tendency = tendency_move(battle, actor, snapshot, away=False)
        for payload in (max(standard, key=lambda item: item.score).payload, simple, tendency):
            self.assertIsNotNone(payload)
            battle.build_queued_action(payload)
            path = ([actor.position, *[Position(**cell) for cell in payload["path"]]]
                    if payload.get("path") else battle.find_path(
                        actor, Position(payload["x"], payload["y"]),
                        max_distance=actor.remaining_normal_move_distance(battle),
                        use_movement_cost=True))
            self.assertGreater(actor.ai_policy._path_value(battle, actor, path), 0)

    def test_dragon_ai_does_not_plan_a_path_from_hidden_enemy_position(self):
        battle, actor, enemy = self.dragon_board()
        path = [Position(2, 2), Position(3, 2), Position(4, 2), Position(5, 2)]
        with mock.patch.object(battle, "unit_can_be_selected", return_value=(False, "隐身")):
            self.assertEqual(actor.ai_policy._path_value(battle, actor, path), 0)
            self.assertEqual(actor.ai_policy._crossing_routes(battle, actor), [])
