"""R212 战国突进 tracks attacks for one cast, including misses and shielded hits."""

import unittest

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero


class SengokuChargeTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle(width=12, height=12)
        self.owner = create_hero("excel_r212", 1)
        self.foe = create_hero("excel_r164", 2)
        self.battle.add_unit(self.owner, Position(3, 5))
        self.battle.add_unit(self.foe, Position(6, 4))
        self.battle.configure_turn_order([self.owner.unit_id, self.foe.unit_id])
        self.battle.start_battle()
        self.foe.current_hp = self.foe.max_health = 10
        self.foe.base_stats.defense, self.foe.current_mana = 4, 2

    def charge(self, dx):
        return {"type": "skill", "unit_id": self.owner.unit_id, "skill_code": "sengoku_charge",
                "direction": {"dx": dx, "dy": 0}}

    def test_evading_into_later_steps_does_not_prompt_a_second_attack(self):
        self.battle.perform_action(self.charge(1))
        queued = self.battle.pending_chain.queued_action
        self.assertEqual((queued.action_type, queued.target_unit_ids), ("attack", [self.foe.unit_id]))
        self.battle.perform_action({"type": "chain_react", "unit_id": self.foe.unit_id,
                                    "action_code": "evasion", "x": 7, "y": 4})
        self.assertIsNone(self.battle.pending_chain)
        self.assertEqual((self.foe.position, self.foe.current_hp), (Position(7, 4), 10))
        self.assertEqual(self.owner.position, Position(7, 5))

    def test_roar_allows_one_new_attack_on_the_same_foe_this_turn(self):
        for dx, landing, hp in ((1, 7, 9.5), (-1, 3, 9)):
            if dx == -1:
                self.battle.perform_action({"type": "skill", "unit_id": self.owner.unit_id,
                                            "skill_code": "sengoku_roar"})
            self.battle.perform_action(self.charge(dx))
            self.assertEqual(self.battle.pending_chain.current_unit_id(), self.foe.unit_id)
            self.battle.perform_action({"type": "chain_skip"})
            self.assertIsNone(self.battle.pending_chain)
            self.assertEqual((self.owner.position, self.foe.current_hp), (Position(landing, 5), hp))

    def test_ai_values_one_shield_break_even_if_adjacent_for_four_steps(self):
        self.foe.current_mana = 0
        skill = self.owner.get_skill("sengoku_charge")
        action = self.charge(1)
        for shields in (0, 1):
            with self.subTest(shields=shields):
                self.foe.shields = shields
                self.foe.position = Position(9, 4)
                one_step = skill.ai_payload_value(self.battle, self.owner, action)
                self.foe.position = Position(6, 4)
                self.assertEqual(one_step, skill.ai_payload_value(self.battle, self.owner, action))
        self.foe.shields = 1
        self.battle.perform_action(action)
        self.assertEqual((self.foe.total_shields(), self.foe.current_hp), (0, 10))
