"""R122 仪式规则的保留回归。"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import MoveContext, Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.ritual_miko import RitualDirectionRecord, RitualShikigamiUnit
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice


class R122ConfirmedRitualRules(unittest.TestCase):
    def board(self, *, decline_barrier=True):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r122", "excel_r031")
        actor = next(unit for unit in battle.player_units(1) if not unit.is_summon)
        enemy = next(unit for unit in battle.player_units(2) if not unit.is_summon)
        if decline_barrier and battle.pending_damage_choice is not None:
            battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                                   "target_unit_id": "decline"})
        actor.position, enemy.position = Position(2, 2), Position(7, 2)
        return battle, actor, enemy

    def test_exact_kit_is_public_and_opening_barrier_is_a_real_choice(self):
        hero = create_hero("excel_r122", 1)
        self.assertEqual([skill.code for skill in hero.skills],
                         ["light_wall", "ritual_barrier", "ritual_shikigami",
                          "ritual_airflow", "ritual_eight", "ritual_dragons", "ritual_world"])
        self.assertTrue(any(entry["code"] == "excel_r122" for entry in list_heroes()))
        battle, actor, _ = self.board(decline_barrier=False)
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt["kind"], "optional_skill_use")
        self.assertIn("use", prompt["options"])
        for chooser in (standard_choice, simple_choice, tendency_choice):
            self.assertEqual(chooser(battle)["target_unit_id"], "use")
        before = actor.current_mana
        battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                               "target_unit_id": "use"})
        self.assertEqual(actor.current_mana, before - 2)
        self.assertTrue(actor.has_status("固有结界"))

    def test_each_successful_path_step_records_a_symbol_and_consumes_a_contiguous_phrase(self):
        battle, actor, _ = self.board()
        record = next(trait for trait in actor.traits if isinstance(trait, RitualDirectionRecord))
        record.on_unit_moved(battle, MoveContext(actor, Position(2, 2), Position(4, 2),
                                                [Position(2, 2), Position(3, 2), Position(4, 2)]))
        self.assertEqual(actor.ritual_directions, "→→")
        record.on_unit_moved(battle, MoveContext(actor, Position(4, 2), Position(5, 2),
                                                [Position(4, 2), Position(5, 2)], cancelled=True))
        self.assertEqual(actor.ritual_directions, "→→")
        actor.ritual_directions = "↖→↙↙→↑↓"
        RitualDirectionRecord.consume(battle, actor, "→↙↙→↑")
        self.assertEqual(actor.ritual_directions, "↖↓")

    def test_shikigami_free_formal_summon_and_three_ai_payloads(self):
        battle, actor, _ = self.board()
        actor.ritual_directions = "→↙↙→↑"
        skill = actor.get_skill("ritual_shikigami")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertTrue(action["available"])
        self.assertTrue(skill.preview(battle, actor)["cells"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(skill.can_use(battle, actor, payload)[0])
        cell = skill.cells(battle, actor)[0]
        before_mana = actor.current_mana
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code, "x": cell.x, "y": cell.y})
        summoned = [unit for unit in battle.player_units(1) if isinstance(unit, RitualShikigamiUnit)]
        self.assertEqual(len(summoned), 1)
        self.assertEqual(len(battle.unit_cells(summoned[0])), 4)
        self.assertEqual(actor.current_mana, before_mana)
        self.assertEqual(actor.ritual_directions, "")

    def test_world_formal_random_destruction_has_no_enemy_chain(self):
        battle, actor, enemy = self.board()
        actor.ritual_directions = "↓↖↗↘↙↑↑↓←→"
        before_mana = actor.current_mana
        with mock.patch.object(battle, "choose_random", return_value=enemy):
            battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                   "skill_code": "ritual_world"})
        self.assertIsNone(battle.pending_chain)
        self.assertFalse(enemy.alive)
        self.assertIn(enemy, battle.destroyed_units)
        self.assertEqual(actor.current_mana, before_mana)
        self.assertEqual(actor.ritual_directions, "")

    def test_area_ritual_rechecks_declared_targets_without_hitting_entrant(self):
        battle, actor, enemy = self.board()
        leaver = create_hero("elite_soldier", 2)
        entrant = create_hero("elite_soldier", 2)
        battle.add_unit(leaver, Position(7, 3))
        battle.add_unit(entrant, Position(7, 6))
        for unit in (enemy, leaver, entrant):
            unit.max_health = unit.current_hp = 10
        actor.ritual_directions = "↑↓←→"
        skill = actor.get_skill("ritual_airflow")
        cells = next(pattern for pattern in skill.patterns(battle, actor)
                     if enemy.position in pattern and leaver.position in pattern
                     and entrant.position not in pattern)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code,
                               "cells": [cell.to_dict() for cell in cells]})
        self.assertIsNotNone(battle.pending_chain)
        leaver.position = Position(6, 6)
        entrant.position = Position(7, 3)
        for _ in range(20):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        self.assertIsNone(battle.pending_chain)
        self.assertLess(enemy.current_hp, 10)
        self.assertEqual(leaver.current_hp, 10)
        self.assertEqual(entrant.current_hp, 10)
        self.assertFalse(entrant.has_status("仪式气流"))


if __name__ == "__main__":
    unittest.main()
