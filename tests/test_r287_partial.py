"""R287 confirmed transformation, end-turn aura and ultimate-reset behavior."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position, Skill
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class _UsedUltimate(Skill):
    is_ultimate = True

    def __init__(self):
        super().__init__("r287_fixture_ultimate", "验证大招", "已使用的大招。",
                         max_uses_per_battle=1, target_mode="self")

    def execute(self, battle, actor, payload):
        pass


class R287ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board(with_ally=False):
        team1 = ["excel_r287", "elite_soldier"] if with_ally else ["excel_r287"]
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(team1, ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r287")
        ally = next((unit for unit in battle.player_units(1) if unit is not actor), None)
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(3, 3), Position(8, 3)
        if ally is not None:
            ally.position = Position(3, 4)
            ally.max_health = ally.current_hp = 20
        enemy.max_health = enemy.current_hp = 20
        actor.max_health = actor.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id]
                                    + ([ally.unit_id] if ally else []))
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_exact_full_kit_is_public(self):
        actor = create_hero("excel_r287", 1)
        self.assertIn("flame_hero_form", actor.skill_map())
        self.assertIn("fly_leap", actor.skill_map())
        self.assertIn("flame_flying_fist", actor.skill_map())
        self.assertIn("flame_flyover", actor.skill_map())
        self.assertTrue(any(trait.name == "炎人周围灼烧" for trait in actor.traits))
        self.assertTrue(any(trait.name == "对敌武将实伤重置大招" for trait in actor.traits))
        self.assertTrue(any(entry["code"] == "excel_r287" for entry in list_heroes()))

    def test_form_stats_start_gate_and_next_turn_reversal(self):
        battle, actor, _, enemy = self.board()
        skill = actor.get_skill("flame_hero_form")
        self.assertEqual((actor.stat("attack"), actor.stat("speed")), (4, 2))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.assertEqual((actor.stat("attack"), actor.stat("speed")), (1, 5))
        self.assertFalse(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        battle.perform_action({"type": "end_turn"})
        self.settle(battle)
        self.assertTrue(skill.can_use(battle, actor)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        self.assertEqual((actor.stat("attack"), actor.stat("speed")), (4, 2))

    def test_aura_hits_adjacent_ally_and_enemy_with_chain(self):
        battle, actor, ally, enemy = self.board(with_ally=True)
        enemy.position = Position(4, 3)
        battle.perform_action({"type": "end_turn"})
        self.assertIsNotNone(battle.pending_chain)
        self.settle(battle)
        for unit in (ally, enemy):
            self.assertEqual(unit.current_hp, 20 - battle.damage_rule.calculate_damage(4, unit.stat("defense")))
        self.assertTrue(any("炎人周围灼烧" in line for line in battle.logs))

    def test_only_actual_enemy_hero_damage_resets_used_ultimate(self):
        battle, actor, ally, enemy = self.board(with_ally=True)
        ultimate = _UsedUltimate().bind(actor)
        actor.skills.append(ultimate)
        ultimate.uses_this_battle = 1
        ultimate.cooldown_remaining = 2
        battle.resolve_damage(DamageContext(source=actor, target=ally, attack_power=0,
                                            raw_damage=1, is_skill=True, action_name="友伤"))
        self.assertEqual(ultimate.uses_this_battle, 1)
        enemy.shields = 1
        battle.resolve_damage(DamageContext(source=actor, target=enemy, attack_power=0,
                                            raw_damage=1, is_skill=True, action_name="先破盾"))
        self.assertEqual(ultimate.uses_this_battle, 1)
        battle.resolve_damage(DamageContext(source=actor, target=enemy, attack_power=0,
                                            raw_damage=1, is_skill=True, action_name="实伤"))
        self.assertEqual((ultimate.uses_this_battle, ultimate.cooldown_remaining), (0, 0))

    def test_player_preview_and_three_ai_routes(self):
        battle, actor, _, enemy = self.board()
        skill = actor.get_skill("flame_hero_form")
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == skill.code)
        self.assertFalse(action["preview"]["requires_target"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual(payload["skill_code"], skill.code)


if __name__ == "__main__":
    unittest.main()
