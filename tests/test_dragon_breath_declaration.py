"""Area dragon breath keeps its declared recipients through the reaction chain."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero


class DragonBreathDeclarationTests(unittest.TestCase):
    @staticmethod
    def board(hero_code):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle([hero_code], ["elite_soldier"])
        actor = next(iter(battle.player_units(1)))
        target = next(iter(battle.player_units(2)))
        leaver = create_hero("elite_soldier", 2)
        entrant = create_hero("elite_soldier", 2)
        actor.position, target.position = Position(1, 2), Position(3, 2)
        battle.add_unit(leaver, Position(3, 3))
        battle.add_unit(entrant, Position(7, 7))
        for unit in (target, leaver, entrant):
            unit.max_health = unit.current_hp = 10
            unit.base_stats.defense = 1
        battle.configure_turn_order([actor.unit_id, target.unit_id,
                                     leaver.unit_id, entrant.unit_id])
        battle.start_current_turn()
        return battle, actor, target, leaver, entrant

    def test_near_and_remote_breath_only_hit_declared_units_still_in_area(self):
        for hero_code, skill_code, mode in (
            ("excel_r292", "dragon_breath", "free"),
            ("excel_r149", "remote_dragon_breath", None),
        ):
            with self.subTest(hero=hero_code):
                battle, actor, target, leaver, entrant = self.board(hero_code)
                skill = actor.get_skill(skill_code)
                cells = next(area for area in skill.patterns(battle, actor)
                             if target.position in area and leaver.position in area
                             and entrant.position not in area)
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": skill.code,
                           "cells": [cell.to_dict() for cell in cells]}
                if mode:
                    payload["choice_code"] = mode
                battle.perform_action(payload)
                self.assertIsNotNone(battle.pending_chain)
                queued = battle.pending_chain.queued_action
                self.assertEqual({target.unit_id, leaver.unit_id},
                                 set(queued.payload["declared_breath_target_ids"]))
                leaver.position = Position(8, 8)
                entrant.position = Position(3, 3)
                for _ in range(30):
                    if battle.pending_chain is None:
                        break
                    battle.perform_action({"type": "chain_skip"})
                self.assertIsNone(battle.pending_chain)
                self.assertLess(target.current_hp, 10)
                self.assertEqual(leaver.current_hp, 10)
                self.assertEqual(entrant.current_hp, 10)


if __name__ == "__main__":
    unittest.main()
