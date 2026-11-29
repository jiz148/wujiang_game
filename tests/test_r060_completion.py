"""R060 answered black-hole and two-stage basic-attack acceptance checks."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.ai import build_attack_candidates
from wujiang.tactical.rooms.simple_ai import _attack_payload as simple_attack
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _attack as tendency_attack
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill

from test_r060_partial import R060ConfirmedRules


class R060Completion(unittest.TestCase):
    def test_three_ai_routes_formally_use_two_area_basic_attack(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemies = R060ConfirmedRules.board(two_enemies=True)
                enemies[1].position = Position(2, 3)
                snapshot = battle.action_snapshot_for(actor)
                action = next(item for item in snapshot["actions"] if item.get("code") == "attack")
                if route == "standard":
                    options = build_attack_candidates(battle, actor, action,
                                                      difficulty_profile("standard"))
                    self.assertTrue(options)
                    payload = max(options, key=lambda option: option.score).payload
                elif route == "simple":
                    payload = simple_attack(battle, actor, snapshot)
                else:
                    payload = tendency_attack(battle, actor, snapshot)
                self.assertIsNotNone(payload)
                self.assertEqual(len(payload["cells"]), 2)
                first, second = next((first, second)
                                     for first_anchor, first, second_anchor, second in
                                     next(t for t in actor.traits if type(t).__name__ == "AbyssSquareAttackTrait")
                                     .paired_patterns(battle, actor)
                                     if payload["cells"] == [first_anchor.to_dict(), second_anchor.to_dict()])
                self.assertFalse(set(first).intersection(second))
                before = [enemy.current_hp for enemy in enemies]
                battle.perform_action(payload)
                R060ConfirmedRules.settle(battle)
                self.assertTrue(any(enemy.current_hp < hp for enemy, hp in zip(enemies, before)))
                self.assertEqual(actor.attacks_used, 1)

    def test_two_areas_must_be_ordered_and_disjoint(self):
        battle, actor, _ = R060ConfirmedRules.board()
        trait = next(t for t in actor.traits if type(t).__name__ == "AbyssSquareAttackTrait")
        preview = trait.basic_attack_preview(battle, actor)
        self.assertTrue(preview["selection"]["ordered"])
        self.assertEqual(preview["selection"]["required_cells"], 2)
        self.assertTrue(all(not set(first).intersection(second)
                            for _, first, _, second in trait.paired_patterns(battle, actor)))
        anchor = trait.patterns(battle, actor)[0][0]
        with self.assertRaises(ActionError):
            battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                                   "cells": [anchor.to_dict(), anchor.to_dict()]})

    def test_second_area_has_own_reaction_and_one_attack_cost(self):
        battle, actor, enemies = R060ConfirmedRules.board(two_enemies=True)
        enemies[1].position = Position(2, 3)
        before = [unit.current_hp for unit in enemies]
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "cells": [Position(4, 2).to_dict(), Position(1, 2).to_dict()]})
        R060ConfirmedRules.settle(battle)
        self.assertTrue(all(unit.current_hp < hp for unit, hp in zip(enemies, before)))
        self.assertEqual(actor.attacks_used, 1)
        self.assertGreaterEqual(sum("放弃了连锁" in line for line in battle.logs), 2)

    def test_second_area_only_hits_declared_recipient_still_there(self):
        battle, actor, enemies = R060ConfirmedRules.board()
        entrant = create_hero("elite_soldier", 2)
        battle.add_unit(entrant, Position(0, 0))
        old_hp, new_hp = enemies[0].current_hp, entrant.current_hp
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "cells": [Position(1, 1).to_dict(), Position(4, 2).to_dict()]})
        self.assertIsNotNone(battle.pending_chain)
        enemies[0].position = Position(9, 9)
        entrant.position = Position(4, 3)
        R060ConfirmedRules.settle(battle)
        self.assertEqual(enemies[0].current_hp, old_hp)
        self.assertEqual(entrant.current_hp, new_hp)
        self.assertEqual(actor.attacks_used, 1)

    def test_black_hole_cost_area_shield_and_terrain(self):
        for size in (2, 3, 5):
            with self.subTest(size=size):
                battle, actor, enemies = R060ConfirmedRules.board()
                target = enemies[0]
                target.current_hp = target.max_health = 20
                target.shields = 1
                skill = actor.get_skill("abyss_black_hole")
                area = next(cells for cells in skill.patterns(battle, actor, size)
                            if target.position in cells)
                wall = next(cell for cell in area if cell != target.position)
                battle.blocked_cells.add((wall.x, wall.y))
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": skill.code, "choice_code": str(size),
                           "cells": [cell.to_dict() for cell in area]}
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
                before_mana = actor.current_mana
                battle.perform_action(payload)
                R060ConfirmedRules.settle(battle)
                self.assertEqual(before_mana - actor.current_mana, size)
                self.assertEqual(len(area), size * size)
                self.assertLess(target.current_hp, target.max_health)
                self.assertNotIn((wall.x, wall.y), battle.blocked_cells)

    def test_black_hole_declared_recipient_snapshot(self):
        battle, actor, enemies = R060ConfirmedRules.board()
        entrant = create_hero("elite_soldier", 2)
        battle.add_unit(entrant, Position(0, 0))
        skill = actor.get_skill("abyss_black_hole")
        area = next(cells for cells in skill.patterns(battle, actor, 2)
                    if enemies[0].position in cells and actor.position not in cells)
        old_hp, new_hp = enemies[0].current_hp, entrant.current_hp
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "choice_code": "2",
                               "cells": [cell.to_dict() for cell in area]})
        self.assertIsNotNone(battle.pending_chain)
        enemies[0].position = Position(9, 9)
        entrant.position = Position(4, 3)
        R060ConfirmedRules.settle(battle)
        self.assertEqual(enemies[0].current_hp, old_hp)
        self.assertEqual(entrant.current_hp, new_hp)

    def test_three_ai_routes_formally_cast_black_hole(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, enemies = R060ConfirmedRules.board()
                action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                              if item.get("code") == "abyss_black_hole")
                if route == "standard":
                    options = build_skill_candidates(battle, actor, action,
                                                     difficulty_profile("standard"), instant_only=False)
                    self.assertTrue(options)
                    payload = max(options, key=lambda option: option.score).payload
                elif route == "simple":
                    payload = simple_skill(battle, actor, action)
                else:
                    payload = tendency_skill(battle, actor, action)
                self.assertIsNotNone(payload)
                skill = actor.get_skill("abyss_black_hole")
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
                hp = enemies[0].current_hp
                mana = actor.current_mana
                battle.perform_action(payload)
                R060ConfirmedRules.settle(battle)
                self.assertLess(enemies[0].current_hp, hp)
                self.assertEqual(mana - actor.current_mana, int(payload["choice_code"]))


if __name__ == "__main__":
    unittest.main()
