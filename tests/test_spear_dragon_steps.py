"""Multi-step movement choices use the current landing while the board awaits replay."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, Position, battle_state_rollback
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice


class SpearDragonStepTests(unittest.TestCase):
    @staticmethod
    def board(enemy_x, steps, enemy_code="bard"):
        battle = Battle(width=12, height=12)
        spear, enemy = create_hero("excel_r204", 1), create_hero(enemy_code, 2)
        battle.add_unit(spear, Position(3, 3))
        battle.add_unit(enemy, Position(enemy_x, 3))
        battle.configure_turn_order([spear.unit_id, enemy.unit_id])
        battle.start_battle()
        spear.base_stats.attack = enemy.base_stats.defense = 4
        enemy.current_hp = enemy.max_health = 10
        battle.roll_die = lambda *args, **kwargs: steps
        return battle, spear, enemy

    @staticmethod
    def start(battle, spear):
        battle.perform_action({"type": "skill", "unit_id": spear.unit_id, "skill_code": "drdush"})

    @staticmethod
    def step(battle, spear, destination):
        battle.perform_action({"type": "damage_choice", "unit_id": spear.unit_id,
                               "target_unit_id": destination})

    def test_route_is_public_and_hits_once_after_moving_away(self):
        battle, spear, enemy = self.board(enemy_x=5, steps=3)
        self.start(battle, spear)
        route = []
        for index, cell in enumerate([Position(4, 3), Position(4, 4), Position(3, 4)], 1):
            prompt = battle.to_public_dict()["pending_damage_choice"]
            self.assertEqual(prompt["action_name"], f"DRDUSH第{index}/3步")
            context = prompt["choice_context"]
            self.assertEqual(context["step_origin"], route[-1] if route else {"x": 3, "y": 3})
            self.assertEqual(context["route_cells"], route)
            self.assertNotIn("drdush_hit_ids", context)
            self.assertEqual(enemy.current_hp, 10)
            self.step(battle, spear, f"{cell.x},{cell.y}")
            route.append(cell.to_dict())
        self.assertEqual(spear.position, Position(3, 4))
        self.assertEqual(enemy.current_hp, 10)
        self.assertEqual(battle.pending_chain.queued_action.payload["effect_code"], "drdush_damage")
        while battle.pending_chain:
            battle.perform_action({"type": "chain_skip"})
        self.assertEqual(enemy.current_hp, 10 - battle.damage_rule.calculate_damage(4, 4))

    def test_all_ai_policies_can_go_beyond_first_ring_on_second_step(self):
        battle, spear, _ = self.board(enemy_x=6, steps=2)
        self.start(battle, spear)
        self.step(battle, spear, "4,3")
        prompt = battle.pending_damage_choice
        skill = spear.get_skill("drdush")
        self.assertEqual(skill.ai_optional_choice_score(battle, spear, prompt, "4,2"), 0)
        self.assertGreater(skill.ai_optional_choice_score(battle, spear, prompt, "5,3"), 0)
        self.assertLess(skill.ai_optional_choice_score(battle, spear, prompt, "2,3"), 0)
        for choose in (standard_choice, simple_choice, tendency_choice):
            with self.subTest(policy=choose.__module__):
                selected = choose(battle)["target_unit_id"]
                self.assertIn(selected, {"5,2", "5,3", "5,4"})
                self.assertIn(selected, prompt["options"])

    def test_ai_probe_also_scores_legal_steps_and_rolls_back(self):
        battle, spear, _ = self.board(enemy_x=7, steps=3)
        with battle_state_rollback(battle):
            spear.get_skill("drdush").execute(battle, spear, {})
            self.assertEqual(spear.position.x, 6)
        self.assertEqual(spear.position, Position(3, 3))

    def test_empty_sweep_reports_why_no_damage_was_queued(self):
        battle, spear, enemy = self.board(enemy_x=9, steps=1)
        self.start(battle, spear)
        self.step(battle, spear, "4,3")
        self.assertEqual(spear.position, Position(4, 3))
        self.assertIsNone(battle.pending_chain)
        self.assertEqual(enemy.current_hp, 10)
        self.assertEqual(sum("DRDUSH移动结束，沿途未波及其他单位" in log for log in battle.logs), 1)

    def test_adjacent_giant_shield_swordsman_can_reduce_or_fully_block_sweep(self):
        for blocked in (True, False):
            with self.subTest(blocked=blocked):
                battle, spear, enemy = self.board(enemy_x=4, steps=1, enemy_code="excel_r256")
                spear.base_stats.attack = 3
                enemy.current_mana = 0
                battle.roll_chance = lambda chance, **kwargs: blocked
                self.start(battle, spear)
                self.step(battle, spear, "3,4")
                while battle.pending_chain:
                    battle.perform_action({"type": "chain_skip"})
                expected = 0 if blocked else battle.damage_rule.calculate_damage(2, 4)
                self.assertEqual(enemy.current_hp, 10 - expected)
                self.assertTrue(any("巨盾剑士完全格挡" in line for line in battle.logs))


class ChaosBreathStepTests(unittest.TestCase):
    @staticmethod
    def first_stage(enemy_x):
        battle = Battle(width=16, height=16)
        dragon, enemy = create_hero("excel_r340", 1), create_hero("bard", 2)
        battle.add_unit(dragon, Position(2, 4))
        battle.add_unit(enemy, Position(enemy_x, 4))
        battle.configure_turn_order([dragon.unit_id, enemy.unit_id])
        battle.start_battle()
        enemy.current_hp = enemy.max_health = 10
        battle.roll_die = lambda *args, **kwargs: 2
        battle.perform_action({"type": "skill", "unit_id": dragon.unit_id, "skill_code": "chaos_breath"})
        battle.perform_action({"type": "damage_choice", "unit_id": dragon.unit_id,
                               "target_unit_id": "6,4"})
        return battle, dragon, enemy

    def test_damage_chain_preserves_next_optional_landing(self):
        battle, dragon, enemy = self.first_stage(8)
        self.assertEqual(battle.pending_chain.queued_action.payload["effect_code"], "chaos_breath_damage")
        battle.perform_action({"type": "chain_skip"})
        prompt = battle.pending_damage_choice
        self.assertEqual(prompt["kind"], "optional_placement")
        self.assertIn("第2/2段", prompt["action_name"])
        battle.perform_action({"type": "damage_choice", "unit_id": dragon.unit_id,
                               "target_unit_id": "decline"})
        self.assertEqual(dragon.position, Position(6, 4))
        self.assertLess(enemy.current_hp, 10)
        self.assertIsNone(battle.pending_damage_choice)

    def test_next_landing_is_scored_from_the_previous_uncommitted_step(self):
        battle, dragon, enemy = self.first_stage(12)
        prompt = battle.pending_damage_choice
        self.assertEqual(prompt["choice_context"]["step_origin"], {"x": 6, "y": 4})
        self.assertIn("10,4", prompt["options"])
        skill = dragon.get_skill("chaos_breath")
        self.assertGreater(skill.ai_optional_choice_score(battle, dragon, prompt, "10,4"), 0)
        self.assertEqual(enemy.current_hp, 10)
