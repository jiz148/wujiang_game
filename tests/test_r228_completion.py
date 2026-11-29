"""Focused R228 owner-turn stat and connected-body reconfiguration."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, Stats
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.original_cyber_dragon import OriginalCyberDragonRebalance
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice


class R228Completion(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r228", "elite_soldier"], ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r228")
        trait = next(component for component in actor.traits
                     if isinstance(component, OriginalCyberDragonRebalance))
        return battle, actor, trait

    @staticmethod
    def choose(battle, option):
        prompt = battle.pending_damage_choice
        assert prompt is not None and option in prompt["options"], (prompt, option)
        battle.perform_action({"type": "damage_choice", "unit_id": prompt["unit_id"],
                               "target_unit_id": option})

    def test_exact_kit_and_player_prompt(self):
        actor = create_hero("excel_r228", 1)
        self.assertEqual({"machine_gun", "missile", "ion_shield"}, set(actor.skill_map()))
        self.assertEqual(1, sum(isinstance(trait, OriginalCyberDragonRebalance)
                                for trait in actor.traits))
        battle, actor, _ = self.board()
        self.assertEqual(actor.unit_id, battle.pending_damage_choice["unit_id"])
        self.assertEqual({"keep", "configure"}, set(battle.pending_damage_choice["options"]))

    def test_formal_allocation_and_connected_body(self):
        battle, actor, trait = self.board()
        actor.base_stats = Stats(2, 2, 2, 2, 4)
        actor.current_mana = 4
        initial = set(battle.unit_cells(actor))
        self.choose(battle, "configure")
        for label, value in zip(("攻", "守", "速", "范"), (5, 3, 2, 1)):
            prompt = battle.pending_damage_choice
            self.assertIn(label, prompt["action_name"])
            self.choose(battle, str(value))
        prompt = battle.pending_damage_choice
        self.assertEqual("required_placement", prompt["kind"])
        anchor = prompt["options"][0]
        self.assertIn(Position(*(int(n) for n in anchor.split(","))), initial)
        self.choose(battle, anchor)
        for _ in range(2):
            prompt = battle.pending_damage_choice
            self.assertEqual("shape", prompt["choice_context"]["stage"])
            options = [value for value in prompt["options"] if value != "finish"]
            self.assertTrue(options)
            self.choose(battle, options[0])
        self.choose(battle, "finish")
        actor = battle.get_unit(actor.unit_id)
        self.assertEqual((5, 3, 2, 1, 1), tuple(getattr(actor.base_stats, name) for name in
                         ("attack", "defense", "speed", "attack_range", "mana")))
        self.assertEqual(1, actor.current_mana)
        cells = set(battle.unit_cells(actor))
        self.assertEqual(3, len(cells))
        seen = {actor.position}
        while True:
            more = {cell for cell in cells - seen
                    if any(cell.offset(dx, dy) in seen for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}
            if not more:
                break
            seen.update(more)
        self.assertEqual(cells, seen)
        self.assertIsNone(battle.pending_damage_choice)

    def test_legality_and_no_hidden_position_leak(self):
        battle, actor, trait = self.board()
        self.choose(battle, "keep")
        anchor = actor.position
        self.assertTrue(trait.body_is_legal(battle, actor, anchor, [anchor], observer_view=False))
        self.assertFalse(trait.body_is_legal(battle, actor, anchor,
                                            [anchor, Position(-1, anchor.y)], observer_view=True))
        self.assertEqual(1, len(trait.body_endpoints(battle, actor)))
        enemy = next(iter(battle.player_units(2)))
        candidate = next(cell for cell in trait.next_cells(battle, actor, anchor, [anchor])
                         if cell not in battle.unit_cells(next(unit for unit in battle.player_units(1)
                                                                if unit is not actor)))
        enemy.position = candidate
        self.assertFalse(trait.body_is_legal(battle, actor, anchor, [anchor, candidate],
                                             observer_view=False))
        self.assertFalse(trait.body_is_legal(battle, actor, anchor, [anchor, candidate],
                                             observer_view=True))
        with mock.patch.object(battle, "unit_can_be_selected", return_value=(False, "隐身")):
            self.assertTrue(trait.body_is_legal(battle, actor, anchor, [anchor, candidate],
                                                observer_view=True))

    def test_all_three_ai_routes_finish_formal_choice_flow(self):
        for name, decide in (("standard", standard_choice), ("simple", simple_choice),
                             ("tendency", tendency_choice)):
            with self.subTest(route=name):
                battle, actor, _ = self.board()
                stages = []
                for _ in range(12):
                    prompt = battle.pending_damage_choice
                    if prompt is None:
                        break
                    stages.append(prompt["choice_context"]["stage"])
                    action = decide(battle)
                    self.assertIn(action["target_unit_id"], prompt["options"])
                    battle.perform_action(action)
                self.assertIsNone(battle.pending_damage_choice)
                self.assertIn("start", stages)
                self.assertIn("stat", stages)
                self.assertIn("anchor", stages)
                self.assertEqual(12, sum(getattr(actor.base_stats, name) for name in
                                         ("attack", "defense", "speed", "attack_range", "mana")))
                self.assertLessEqual(len(battle.unit_cells(actor)), 6)


if __name__ == "__main__":
    unittest.main()
