"""R292 answered friendly healing and straight four-cell Heaven Wrath."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill

from test_r292_fire_partial import R292HeavenFire


class R292Completion(unittest.TestCase):
    @staticmethod
    def board():
        battle, actor, enemy, friend = R292HeavenFire.board(ally=True)
        assert friend is not None
        friend.current_hp = friend.max_health / 2
        return battle, actor, enemy, friend

    def test_exact_full_kit_and_straight_wrath_patterns(self):
        actor = create_hero("excel_r292", 1)
        self.assertIn("hysterical_heaven_wrath", actor.skill_map())
        battle, actor, enemy, friend = self.board()
        friend.position = Position(4, 2)
        skill = actor.get_skill("hysterical_heaven_wrath")
        patterns = skill.patterns(battle, actor)
        self.assertTrue(patterns)
        self.assertTrue(all(len(cells) == 4 and
                            (len({cell.x for cell in cells}) == 1 or
                             len({cell.y for cell in cells}) == 1) and
                            max(cell.x for cell in cells) - min(cell.x for cell in cells) <= 3 and
                            max(cell.y for cell in cells) - min(cell.y for cell in cells) <= 3
                            for cells in patterns))
        self.assertTrue(any(enemy.position in cells and friend.position in cells
                            for cells in patterns))
        self.assertEqual("choice_pattern", skill.preview(battle, actor)["selection"]["mode"])

    def test_wrath_formally_damages_enemy_and_heals_ally(self):
        battle, actor, enemy, friend = self.board()
        friend.position = Position(4, 2)
        skill = actor.get_skill("hysterical_heaven_wrath")
        cells = next(cells for cells in skill.patterns(battle, actor)
                     if enemy.position in cells and friend.position in cells)
        before_enemy, before_friend = enemy.current_hp, friend.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "choice_code": "paid",
                               "cells": [cell.to_dict() for cell in cells]})
        R292HeavenFire.settle(battle)
        self.assertLess(enemy.current_hp, before_enemy)
        self.assertEqual(min(friend.max_health, before_friend + friend.max_health / 4),
                         friend.current_hp)
        self.assertEqual(1, skill.uses_this_turn)

    def test_god_wind_and_fire_heal_each_declared_ally(self):
        for code in ("hysterical_god_wind", "hysterical_heaven_fire"):
            with self.subTest(skill=code):
                battle, actor, enemy, friend = self.board()
                skill = actor.get_skill(code)
                cells = next(cells for cells in skill.patterns(battle, actor)
                             if friend.position in cells and enemy.position in cells)
                before = friend.current_hp
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": code, "choice_code": "free",
                                       "cells": [cell.to_dict() for cell in cells]})
                R292HeavenFire.settle(battle)
                self.assertEqual(before + friend.max_health / 4, friend.current_hp)
                self.assertLess(enemy.current_hp, enemy.max_health)

    def test_entrant_after_declaration_receives_no_unchained_heal(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r292", "elite_soldier", "elite_soldier"],
                                   ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r292")
        friends = [unit for unit in battle.player_units(1) if unit is not actor]
        enemy = next(iter(battle.player_units(2)))
        actor.position = Position(1, 2)
        friends[0].position, friends[1].position = Position(3, 3), Position(9, 9)
        enemy.position = Position(3, 2)
        for friend in friends:
            friend.current_hp = friend.max_health / 2
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, *[unit.unit_id for unit in friends]])
        battle.start_current_turn()
        skill = actor.get_skill("hysterical_heaven_fire")
        cells = [Position(3, 2), Position(3, 3), Position(4, 2), Position(4, 3)]
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "choice_code": "paid",
                               "cells": [cell.to_dict() for cell in cells]})
        self.assertIsNotNone(battle.pending_chain)
        friends[1].position = Position(4, 3)
        R292HeavenFire.settle(battle)
        self.assertEqual(friends[0].max_health * 0.75, friends[0].current_hp)
        self.assertEqual(friends[1].max_health / 2, friends[1].current_hp)

    def test_free_and_paid_each_have_their_own_turn_use(self):
        for order in (("free", "paid"), ("paid", "free")):
            with self.subTest(order=order):
                battle, actor, enemy, friend = self.board()
                skill = actor.get_skill("hysterical_heaven_fire")
                cells = next(cells for cells in skill.patterns(battle, actor)
                             if enemy.position in cells)
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": skill.code,
                           "cells": [cell.to_dict() for cell in cells]}
                for mode in order:
                    self.assertTrue(skill.can_use(battle, actor,
                                                  {**payload, "choice_code": mode})[0])
                    battle.perform_action({**payload, "choice_code": mode})
                    R292HeavenFire.settle(battle)
                    self.assertFalse(skill.can_use(battle, actor,
                                                   {**payload, "choice_code": mode})[0])
                self.assertEqual(2, skill.uses_this_turn)
                self.assertEqual(1, skill.free_uses_this_turn)
                self.assertFalse(skill.can_use(battle, actor)[0])

    def test_three_ai_routes_choose_legal_ally_heal_and_wrath(self):
        for code in ("hysterical_god_wind", "hysterical_heaven_wrath", "hysterical_heaven_fire"):
            with self.subTest(skill=code):
                battle, actor, enemy, friend = self.board()
                enemy.position = Position(10, 10)
                skill = actor.get_skill(code)
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == code)
                candidates = build_skill_candidates(battle, actor, action,
                                                     difficulty_profile("standard"), instant_only=False)
                self.assertTrue(candidates)
                for payload in (max(candidates, key=lambda candidate: candidate.score).payload,
                                simple_skill(battle, actor, action),
                                tendency_skill(battle, actor, action)):
                    self.assertIsNotNone(payload)
                    self.assertTrue(skill.can_use(battle, actor, payload)[0])
                    self.assertTrue(any(friend.position in cells for cells in
                                        [battle.payload_positions(payload, "cells")]))

    def test_three_ai_routes_formally_cast_all_mixed_area_skills(self):
        for code in ("hysterical_god_wind", "hysterical_heaven_wrath", "hysterical_heaven_fire"):
            for route in ("standard", "simple", "tendency"):
                with self.subTest(skill=code, route=route):
                    battle, actor, enemy, friend = self.board()
                    enemy.position = Position(10, 10)
                    skill = actor.get_skill(code)
                    action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                                  if item.get("code") == code)
                    if route == "standard":
                        candidates = build_skill_candidates(
                            battle, actor, action, difficulty_profile("standard"), instant_only=False)
                        payload = max(candidates, key=lambda candidate: candidate.score).payload
                    elif route == "simple":
                        payload = simple_skill(battle, actor, action)
                    else:
                        payload = tendency_skill(battle, actor, action)
                    self.assertIsNotNone(payload)
                    before = friend.current_hp
                    battle.perform_action(payload)
                    R292HeavenFire.settle(battle)
                    self.assertEqual(before + friend.max_health / 4, friend.current_hp)


if __name__ == "__main__":
    unittest.main()
