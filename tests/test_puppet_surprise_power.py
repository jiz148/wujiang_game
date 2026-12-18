"""R307's burst is a skill hit at power four, with ordinary area reactions."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.overlaid_mecha_king import MagneticStormStatus
from wujiang.tactical.heroes.puppet_twelve import PuppetCopyUnit
from wujiang.tactical.heroes.registry import create_battle


class PuppetSurprisePowerTests(unittest.TestCase):
    @staticmethod
    def board(opponent="bard"):
        battle = create_battle("excel_r307", opponent)
        battle.width = battle.height = 16
        root, enemy = battle.player_units(1)[0], battle.player_units(2)[0]
        root.position, enemy.position = Position(2, 2), Position(6, 4)
        battle.configure_turn_order([root.unit_id, enemy.unit_id])
        battle.start_current_turn()
        enemy.max_health = enemy.current_hp = 5
        copy = PuppetCopyUnit(1, root)
        battle.summon_unit(copy, Position(5, 4), summoner=root)
        copy.turn_ready = True
        return battle, root, copy, enemy, {
            "type": "skill", "unit_id": copy.unit_id, "skill_code": "puppet_surprise",
        }

    def finish_chain(self, battle):
        for _ in range(8):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        self.assertIsNone(battle.pending_chain)

    def test_attack_four_checks_each_defense_including_allies(self):
        for defense, loss in ((3, 1), (4, 0.5), (5, 0.25)):
            with self.subTest(defense=defense):
                battle, root, copy, enemy, action = self.board()
                root.position = Position(4, 4)
                root.max_health = root.current_hp = 5
                root.base_stats.defense = 4
                enemy.base_stats.defense = defense
                battle.perform_action(action)
                self.finish_chain(battle)
                self.assertEqual((root.current_hp, enemy.current_hp), (4.5, 5 - loss))
                self.assertFalse(copy.alive)

    def test_immune_rei_takes_no_damage_or_reaction_and_ai_declines(self):
        battle, _, copy, rei, action = self.board("excel_r117")
        self.assertTrue(rei.magic_immunity)
        before = (rei.current_hp, rei.current_mana)
        self.assertLess(copy.get_skill("puppet_surprise").ai_payload_value(battle, copy, action), 0)
        battle.perform_action(action)
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((rei.current_hp, rei.current_mana), before)
        self.assertFalse(copy.alive)

    def test_rei_can_evade_when_immunity_is_suppressed_and_must_leave_the_ring(self):
        for destination, loss in ((Position(7, 4), 0), (Position(6, 5), 1)):
            with self.subTest(destination=destination):
                battle, _, copy, rei, action = self.board("excel_r117")
                rei.add_status(MagneticStormStatus(), source=copy)
                self.assertFalse(rei.magic_immunity)
                mana = rei.current_mana
                queued = battle.build_queued_action(action)
                self.assertEqual(len(queued.target_cells), 8)
                self.assertIn(Position(6, 5), queued.target_cells)
                self.assertNotIn(copy.position, queued.target_cells)
                battle.perform_action(action)
                self.assertTrue(copy.alive)
                self.assertIsNotNone(battle.pending_chain)
                options = battle.pending_chain.options_by_unit[rei.unit_id]
                self.assertIn("evasion", {option.action_code for option in options})
                battle.perform_action({"type": "chain_react", "unit_id": rei.unit_id,
                                       "action_code": "evasion", **destination.to_dict()})
                self.finish_chain(battle)
                self.assertEqual((rei.position, rei.current_hp, rei.current_mana), (destination, 5 - loss, mana - 0.5))
                self.assertFalse(copy.alive)

    def test_ai_values_effective_damage_without_spending_a_shield_or_destroying_the_copy(self):
        battle, root, copy, enemy, action = self.board()
        skill = copy.get_skill("puppet_surprise")
        enemy.base_stats.defense = 4
        score = skill.ai_payload_value(battle, copy, action)
        self.assertGreater(score, 0)
        enemy.base_stats.defense = 3
        self.assertGreater(skill.ai_payload_value(battle, copy, action), score)
        enemy.shields = 1
        self.assertLess(skill.ai_payload_value(battle, copy, action), 0)
        self.assertEqual((enemy.current_hp, enemy.total_shields()), (5, 1))
        self.assertTrue(copy.alive)
        self.assertIsNone(battle.resolving_action)
        enemy.shields = 0
        root.position = Position(4, 4)
        root.base_stats.defense = 3
        self.assertLess(skill.ai_payload_value(battle, copy, action), 0)


if __name__ == "__main__":
    unittest.main()
