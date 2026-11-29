"""R208 lifesteal and enemy-chain immunity retained after completing possession."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.ed_r208 import EdUnchainableActionsTrait
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes


class R208ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(enemy_code="excel_r031"):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r208", enemy_code)
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(4, 3)
        return battle, actor, enemy

    def test_exact_kit_is_public_after_completion(self):
        actor = create_hero("excel_r208", 1)
        self.assertEqual([type(trait).__name__ for trait in actor.traits],
                         ["AttackLifeStealTrait", "EdUnchainableActionsTrait"])
        self.assertEqual([skill.code for skill in actor.skills], ["ed_possess", "ed_detach"])
        self.assertTrue(any(entry["code"] == "excel_r208" for entry in list_heroes()))

    def test_enemy_cannot_chain_attack_even_when_reaction_was_legal(self):
        battle, actor, enemy = self.board()
        queued = battle.build_queued_action({"type": "attack", "unit_id": actor.unit_id,
                                             "target_unit_id": enemy.unit_id})
        trait = next(trait for trait in actor.traits if isinstance(trait, EdUnchainableActionsTrait))
        actor.traits.remove(trait)
        try:
            self.assertTrue(battle.available_reaction_options(enemy, queued))
        finally:
            actor.traits.append(trait)
        self.assertFalse(battle.available_reaction_options(enemy, queued))
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.assertIsNone(battle.pending_chain)

    def test_formal_hit_heals_owner_by_one_quarter(self):
        battle, actor, enemy = self.board("excel_r208")
        actor.current_hp = actor.max_health - 0.5
        enemy.max_health = enemy.current_hp = 10
        before = actor.current_hp
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": enemy.unit_id})
        self.assertLess(enemy.current_hp, 10)
        self.assertEqual(actor.current_hp, before + 0.25)
