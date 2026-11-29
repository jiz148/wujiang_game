"""R236 confirmed body and ancient magnitude; unresolved attack/mount stay hidden."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R236ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r236", "elite_soldier"], ["excel_r031"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r236")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(2, 3), Position(5, 3)
        ally.max_health = ally.current_hp = 20
        enemy.max_health = enemy.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    @staticmethod
    def cast(battle, actor):
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "ancient_magnitude"})

    def test_exact_hidden_kit_and_fixed_body(self):
        actor = create_hero("excel_r236", 1)
        self.assertEqual({"giant_rock_horse", "knockback", "super_large_pierce",
                          "mountain_collapse_slash", "ancient_magnitude", "mountain_axe"},
                         set(actor.skill_map()))
        self.assertEqual(4, len(actor.footprint_offsets))
        self.assertTrue(any(item["code"] == "excel_r236" for item in list_heroes()))
        battle, actor, _, _ = self.board()
        self.assertEqual(4, len(battle.unit_cells(actor)))
        self.assertEqual(12, len(actor.get_skill("ancient_magnitude").preview(battle, actor)["cells"]))

    def test_one_public_die_shared_by_ally_and_enemy(self):
        battle, actor, ally, enemy = self.board()
        skill = actor.get_skill("ancient_magnitude")
        with mock.patch.object(battle, "roll_die", return_value=6) as die:
            self.cast(battle, actor)
            self.settle(battle)
            self.assertGreaterEqual(die.call_count, 1)  # AI probes may replay the cast.
        self.assertEqual(skill.uses_this_battle, 1)
        self.assertLess(ally.current_hp, 20)
        self.assertLess(enemy.current_hp, 20)
        self.assertEqual(1, sum("远古震级公开掷出 6 点" in line for line in battle.logs))
        self.assertTrue(any("等待玩家 2 的连锁响应" in line for line in battle.logs))
        self.assertFalse(skill.can_use(battle, actor)[0])

    def test_half_pierce_breaks_one_shield_but_magic_immunity_still_blocks(self):
        battle, actor, ally, enemy = self.board()
        ally.position = Position(10, 10)
        enemy.shields = 2
        with mock.patch.object(battle, "roll_die", return_value=6):
            self.cast(battle, actor)
            self.settle(battle)
        self.assertEqual(enemy.shields, 1)
        self.assertLess(enemy.current_hp, 20)

        immune_battle, immune_actor, _, immune_enemy = self.board()
        immune_enemy.magic_immunity = True
        immune_enemy.shields = 2
        with mock.patch.object(immune_battle, "roll_die", return_value=6):
            self.cast(immune_battle, immune_actor)
            self.settle(immune_battle)
        self.assertEqual((immune_enemy.current_hp, immune_enemy.shields), (20, 2))

    def test_mounted_preview_uses_summon_body_ring(self):
        battle, actor, ally, enemy = self.board()
        actor.position = Position(6, 6)
        ally.position = Position(1, 1)
        enemy.position = Position(7, 9)
        mount = create_hero("elite_soldier", 1)
        mount.is_summon = True
        mount.summoner_id = actor.unit_id
        mount.position = actor.position
        mount.set_footprint_offsets([(dx, dy) for dy in range(3) for dx in range(2)])
        battle.units[mount.unit_id] = mount
        actor.mounted_on_unit_id = mount.unit_id
        preview = actor.get_skill("ancient_magnitude").preview(battle, actor)
        self.assertIn(enemy.unit_id, preview["target_unit_ids"])
        self.assertEqual(14, len(preview["cells"]))
        with mock.patch.object(battle, "roll_die", return_value=6):
            self.cast(battle, actor)
            self.settle(battle)
        self.assertLess(enemy.current_hp, 20)

    def test_player_preview_and_three_ai_routes(self):
        battle, actor, ally, enemy = self.board()
        ally.position = Position(10, 10)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "ancient_magnitude")
        self.assertFalse(action["preview"]["requires_target"])
        self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        skill = actor.get_skill("ancient_magnitude")
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual("ancient_magnitude", payload["skill_code"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])


if __name__ == "__main__":
    unittest.main()
