"""A paused action keeps its published dice and chance results across requests."""

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero


class ChoiceDieReplayTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        self.battle = Battle(width=12, height=12)
        self.spear = create_hero("excel_r204", 1)
        self.target = create_hero("bard", 2)
        self.battle.add_unit(self.spear, Position(4, 5))
        self.battle.add_unit(self.target, Position(7, 5))

    def cast(self, *others):
        units = [self.spear, self.target, *others]
        self.battle.configure_turn_order([unit.unit_id for unit in units])
        self.battle.start_battle()
        self.target.current_mana = 0
        self.target.base_stats.defense = 3
        self.target.current_hp = self.target.max_health = 10
        random.seed(1)  # The next six-sided draws are 2, 5, 1, 3.
        self.battle.perform_action({
            "type": "skill", "unit_id": self.spear.unit_id, "skill_code": "drdush",
            "_choice_rolls": (("die", "DRDUSH六面骰", 6, 1, 6),),  # A client cannot set the result.
        })

    def choose(self, value):
        prompt = self.battle.pending_damage_choice
        self.battle.perform_action({
            "type": "damage_choice", "unit_id": prompt["unit_id"], "target_unit_id": value,
            "_choice_rolls": (("die", "DRDUSH六面骰", 6, 1, 6),),
        })

    def expected_stream_after(self, draws):
        live = random.Random(0)
        live.setstate(random.getstate())
        for _ in range(draws):
            live.randint(1, 6)
        return live.getstate()

    def test_interleaved_draws_cannot_shorten_route_or_lose_last_step_damage(self):
        self.cast()
        public = self.battle.to_public_dict()["pending_damage_choice"]
        self.assertNotIn("_choice_rolls", public)
        self.assertEqual(public["action_name"], "DRDUSH第1/2步")
        self.assertEqual(random.randint(1, 6), 2)  # Another room advances the live stream.
        self.choose("5,5")
        self.assertEqual(self.battle.pending_damage_choice["action_name"], "DRDUSH第2/2步")
        self.assertEqual(random.randint(1, 6), 5)
        expected = self.expected_stream_after(1)
        with self.assertRaises(ActionError):
            self.choose("11,11")
        self.choose("6,5")
        self.assertEqual(random.getstate(), expected)
        self.assertIsNone(self.battle.pending_damage_choice)
        self.assertEqual(self.spear.position, Position(6, 5))
        self.assertEqual(self.target.current_hp, 9.5)
        self.assertEqual(sum("DRDUSH掷出 2" in line for line in self.battle.logs), 1)
        self.assertNotIn("_choice_roll_replay", vars(self.battle))

    def test_reroll_and_original_die_are_replayed_separately_until_the_last_choice(self):
        gambler = create_hero("excel_r357", 1)
        self.battle.add_unit(gambler, Position(1, 1))
        self.cast(gambler)
        prompt = self.battle.pending_damage_choice
        self.assertEqual(prompt["kind"], "probability_reroll")
        self.assertEqual(prompt["choice_context"]["outcome"], "2")
        self.assertEqual(random.randint(1, 6), 2)
        self.choose("reroll")
        self.assertEqual(self.battle.pending_damage_choice["choice_context"]["outcome"], "1")
        self.assertEqual(random.randint(1, 6), 5)
        self.choose("decline")
        self.assertEqual(self.battle.pending_damage_choice["action_name"], "DRDUSH第1/1步")
        expected = self.expected_stream_after(2)
        self.choose("5,5")
        self.assertIsNone(self.battle.pending_damage_choice)
        self.assertEqual(random.getstate(), expected)
        self.assertEqual(self.spear.position, Position(5, 5))
        self.assertTrue(any("结果 2 无效，重新得到 1" in line for line in self.battle.logs))
        self.assertEqual(sum("DRDUSH掷出 1" in line for line in self.battle.logs), 1)
        reroll = gambler.get_skill("gambler_desperate_reroll")
        self.assertEqual(reroll.remaining_probability_rerolls(self.battle), 2)

    def test_escape_that_already_triggered_does_not_fail_while_choosing_destination(self):
        victim = create_hero("excel_r098", 2)
        self.battle.add_unit(victim, Position(5, 5))
        self.battle.configure_turn_order([self.spear.unit_id, victim.unit_id, self.target.unit_id])
        self.battle.start_battle()
        victim.current_mana = self.target.current_mana = 0
        hp = victim.current_hp
        # The reaction window draws first. The following hit must trigger
        # Qreener's one-in-three escape so we can test resuming that choice.
        random.seed(4)
        self.battle.perform_action({"type": "attack", "unit_id": self.spear.unit_id,
                                    "target_unit_id": victim.unit_id})
        while self.battle.pending_chain and not self.battle.pending_damage_choice:
            self.battle.perform_action({"type": "chain_skip"})
        prompt = self.battle.pending_damage_choice
        self.assertEqual(prompt["kind"], "required_placement")
        self.assertIn("5,7", prompt["options"])
        random.seed(2)  # The next draw would fail the one-in-three check.
        self.choose("5,7")
        self.assertEqual(victim.position, Position(5, 7))
        self.assertEqual(victim.current_hp, hp)
        self.assertIsNone(self.battle.pending_damage_choice)

    def test_unprompted_rolls_are_independent(self):
        random.seed(1)
        expected = self.expected_stream_after(2)
        self.assertEqual([self.battle.roll_die(6, action_name="测试骰") for _ in range(2)], [2, 5])
        self.assertEqual(random.getstate(), expected)
        self.assertNotIn("_choice_roll_replay", vars(self.battle))
