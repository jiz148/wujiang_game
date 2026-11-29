"""R140 retained attack, stealth and chain rules alongside its new skills."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, StatusEffect
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.heroes.xiaoyue_r140 import XiaoyueChainSkillSeal
from wujiang.tactical.rooms.ai import build_attack_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _attack_payload as simple_attack
from wujiang.tactical.rooms.tendency.decide import _attack as tendency_attack


class R140ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(*, two_enemies=False):
        opponents = ["excel_r031", "elite_soldier"] if two_enemies else ["excel_r031"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r140"], opponents)
        actor = next(iter(battle.player_units(1)))
        enemies = list(battle.player_units(2))
        actor.position = Position(3, 3)
        enemies[0].position = Position(4, 3)
        enemies[0].max_health = enemies[0].current_hp = 10
        if two_enemies:
            enemies[1].position = Position(4, 4)
            enemies[1].max_health = enemies[1].current_hp = 10
        return battle, actor, enemies

    @staticmethod
    def settle(battle):
        for _ in range(16):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        raise AssertionError("R140 chain did not settle")

    def test_exact_kit_public_after_completion(self):
        actor = create_hero("excel_r140", 1)
        self.assertTrue(any(item.name == "攻击2×2" for item in actor.traits))
        self.assertTrue(any(item.name == "不能隐身" for item in actor.traits))
        self.assertTrue(any(item.name == "连锁封技" for item in actor.traits))
        self.assertEqual([skill.code for skill in actor.skills],
                         ["pierce", "protection", "xiaoyue_vacuum", "xiaoyue_release"])
        self.assertTrue(any(entry["code"] == "excel_r140" for entry in list_heroes()))

    def test_square_attack_player_preview_three_ai_and_formal_recipients(self):
        battle, actor, enemies = self.board(two_enemies=True)
        snapshot = battle.action_snapshot_for(actor)
        action = next(item for item in snapshot["actions"] if item.get("code") == "attack")
        self.assertEqual(action["preview"]["selection"]["mode"], "pattern_cells")
        anchor = Position(4, 3)
        self.assertIn(anchor.to_dict(), action["preview"]["cells"])
        standard = build_attack_candidates(battle, actor, action, difficulty_profile("standard"))
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_attack(battle, actor, snapshot),
                        tendency_attack(battle, actor, snapshot)):
            self.assertIsNotNone(payload)
            self.assertEqual(len(payload["cells"]), 1)
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "cells": [anchor.to_dict()]})
        self.settle(battle)
        self.assertTrue(all(enemy.current_hp < 10 for enemy in enemies))
        self.assertEqual(actor.attacks_used, 1)

    def test_no_stealth_even_when_another_effect_grants_it(self):
        battle, actor, _ = self.board()
        actor.add_status(StatusEffect("隐身", "外部授予隐身"), source=actor)
        self.assertFalse(actor.is_stealthed())
        trait = next(item for item in actor.traits if item.name == "不能隐身")
        self.assertTrue(trait.accepts_status(StatusEffect("隐身", "")) is False)

    def test_real_enemy_reaction_seals_only_used_skill_after_chain(self):
        battle, actor, enemies = self.board()
        enemy = enemies[0]
        wall = enemy.get_skill("natsume_wind_wall")
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "cells": [Position(4, 3).to_dict()]})
        self.assertIsNotNone(battle.pending_chain)
        battle.perform_action({"type": "chain_react", "unit_id": enemy.unit_id,
                               "action_code": wall.code,
                               "target_unit_ids": [enemy.unit_id]})
        seal = next(item for item in enemy.statuses if isinstance(item, XiaoyueChainSkillSeal))
        self.assertEqual(seal.skill_code, wall.code)
        self.assertTrue(seal.blocks_skill_use(battle, enemy, wall)[0])
        other = next(item for item in enemy.skills if item.code != wall.code)
        self.assertFalse(seal.blocks_skill_use(battle, enemy, other)[0])
        self.settle(battle)
        self.assertEqual(enemy.current_hp, 10)
        self.assertTrue(any("挡住了" in line for line in battle.logs))
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(seal.duration, 1)
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        self.assertNotIn(seal, enemy.statuses)


if __name__ == "__main__":
    unittest.main()
