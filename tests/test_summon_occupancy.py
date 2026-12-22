"""Summoning uses unoccupied bodies. Once on the board, movement rules resume."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from wujiang.tactical.engine.core import ActionError, Battle, Position, StatusEffect
from wujiang.tactical.heroes.first_five import MedusaSummon
from wujiang.tactical.heroes.mechanics.world_seed import JudgmentStoneSummon
from wujiang.tactical.heroes.proud_knight import HolyWarhorse, SteelHorse
from wujiang.tactical.heroes.registry import create_battle, create_hero
from wujiang.tactical.heroes.tree_moss import WorldTreeSummon


class SummonOccupancyTests(unittest.TestCase):
    def test_world_tree_rejects_five_by_one_gate_in_non_anchor_cells(self):
        battle = create_battle(["excel_r387"], ["excel_r170"])
        battle.width = battle.height = 10
        gate, moss = battle.player_units(1)[0], battle.player_units(2)[0]
        gate.position, moss.position = Position(4, 5), Position(4, 3)
        battle.configure_turn_order([gate.unit_id, moss.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "skill", "unit_id": gate.unit_id,
                               "skill_code": "carapace_expand", "option_code": "5x1@2,5"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(len(battle.unit_cells(gate)), 5)
        self.assertTrue(gate.standable_terrain)
        self.assertFalse(battle.units_at(Position(3, 4)))

        action = next(a for a in battle.action_snapshot_for(moss)["actions"]
                      if a["code"] == "world_tree")
        skill = moss.get_skill("world_tree")
        choices = {item["code"] for item in action["preview"]["selection"]["options"]}
        self.assertEqual(choices, {p["option_code"] for p in skill.ai_payload_candidates(battle, moss, action)})
        self.assertNotIn("3,4", choices)
        self.assertIn("3,0", choices)
        invalid = {"type": "skill", "unit_id": moss.unit_id, "skill_code": "world_tree",
                   "option_code": "3,4"}
        with self.assertRaises(ActionError):
            battle.perform_action(invalid)
        self.assertEqual(skill.uses_this_battle, 0)
        with self.assertRaises(ActionError):
            battle.summon_unit(WorldTreeSummon(2), Position(3, 4), summoner=moss)
        battle.perform_action({**invalid, "option_code": "3,0"})
        tree = next(u for u in battle.player_units(2) if u.hero_code == "world_tree_summon")
        self.assertEqual(len(battle.unit_cells(tree)), 9)
        self.assertTrue(moss.magic_immunity)
        self.assertEqual(battle.units_at(Position(4, 5)), [gate])

    def test_terrain_blocks_entry_for_either_side_but_not_later_displacement(self):
        for team in (1, 2):
            with self.subTest(team=team):
                battle = Battle(width=8, height=8)
                gate = create_hero("excel_r387", team)
                cell = Position(3, 3)
                battle.add_unit(gate, cell)
                unit = MedusaSummon(1)
                self.assertTrue(battle.is_occupied(cell, mover=unit))
                self.assertFalse(battle.can_place_unit(unit, cell))
                with self.assertRaises(ActionError):
                    battle.add_unit(unit, cell)
                battle.summon_unit(unit, Position(2, 3))
                self.assertFalse(battle.is_occupied(cell, mover=unit))
                battle.move_unit(unit, cell, via_skill=True, max_distance=1)
                self.assertEqual(battle.units_at(cell), [gate, unit])
                self.assertIs(battle.unit_at(cell), unit)

    def test_independent_hero_summons_also_need_an_empty_cell(self):
        battle = Battle(width=8, height=8)
        cell = Position(3, 3)
        battle.add_unit(create_hero("excel_r387", 2), cell)
        unit = create_hero("excel_r281", 1)
        self.assertFalse(unit.is_summon)
        self.assertFalse(battle.can_place_unit(unit, cell, summoning=True))
        with self.assertRaises(ActionError):
            battle.summon_unit(unit, cell)
        self.assertNotIn(unit.unit_id, battle.units)

    def test_ai_placement_batch_distinguishes_entry_and_later_movement(self):
        from wujiang.tactical import prediction
        from wujiang.tactical.placement_queries import legal_placement_batch
        from wujiang.tactical.rooms import ai

        battle = Battle(width=8, height=8)
        # A plain terrain flag exercises the fast path. The gate's dynamic
        # terrain property already takes the ordinary geometry path.
        ground = create_hero("bard", 1)
        ground.standable_terrain = True
        battle.add_unit(ground, Position(4, 4))
        tree = WorldTreeSummon(1)
        cells = [Position(x, y) for x in range(8) for y in range(8)]
        with patch.dict(os.environ, WUJIANG_AI_EXPECTATION_METHOD="direct",
                        WUJIANG_AI_DIRECT_PLACEMENT_BATCHES="1"), prediction.prediction_rules(True):
            with ai.ai_enemy_view(battle, 1):
                before = legal_placement_batch(battle, tree, cells)
                self.assertEqual(before, [c for c in cells if battle.can_place_unit(tree, c)])
                self.assertNotIn(Position(2, 2), before)
                battle.add_unit(tree, Position(0, 0))
                after = legal_placement_batch(battle, tree, cells)
                self.assertEqual(after, [c for c in cells if battle.can_place_unit(tree, c, ignore=tree)])
                self.assertIn(Position(2, 2), after)

    def test_only_personal_mount_can_spawn_under_its_rider(self):
        battle = Battle(width=8, height=8)
        rider = create_hero("bard", 1)
        cell = Position(3, 3)
        battle.add_unit(rider, cell)
        public = HolyWarhorse(1)
        self.assertFalse(battle.can_place_unit(public, cell))
        battle.summon_unit(public, Position(2, 3))
        battle.move_unit(public, cell, max_distance=1)
        self.assertIs(battle.mounted_unit_for(rider), public)
        battle.move_unit(rider, Position(4, 3), max_distance=1)
        horse = SteelHorse(1)
        horse.is_mount = True
        horse.mount_owner_id = rider.unit_id
        self.assertTrue(battle.can_place_unit(horse, rider.position))
        battle.add_unit(create_hero("excel_r387", 2), Position(4, 4))
        self.assertFalse(battle.can_place_unit(horse, rider.position))
        with self.assertRaises(ActionError):
            battle.summon_unit(horse, rider.position, summoner=rider)

    def test_impact_and_hidden_units_dont_grant_generic_summon_overlap(self):
        battle = Battle(width=8, height=8)
        enemy = create_hero("bard", 2)
        cell = Position(4, 2)
        battle.add_unit(enemy, cell)
        stone = JudgmentStoneSummon(1, "caster")
        self.assertFalse(battle.can_place_unit(stone, cell))
        enemy.add_status(StatusEffect("隐身", ""))
        self.assertFalse(battle.can_place_unit(stone, cell))
        battle.add_unit(stone, Position(3, 2))
        self.assertTrue(battle.can_place_unit(stone, cell, ignore=stone))
        self.assertTrue(battle.can_place_unit(MedusaSummon(1), cell, allow_stealth_overlap=True))

    def test_removed_and_banished_units_do_not_block_fresh_bodies(self):
        battle = Battle(width=8, height=8)
        gate = create_hero("excel_r387", 1)
        cell = Position(4, 4)
        battle.add_unit(gate, cell)
        tree = WorldTreeSummon(1)
        self.assertFalse(battle.can_place_unit(tree, Position(2, 2)))
        gate.banished = True
        self.assertTrue(battle.can_place_unit(tree, Position(2, 2)))
        gate.banished = False
        battle.remove_unit(gate)
        self.assertTrue(battle.can_place_unit(tree, Position(2, 2)))
