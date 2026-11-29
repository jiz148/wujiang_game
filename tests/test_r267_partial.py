"""Focused source-confirmed R267 behavior while the hero stays hidden."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position, QueuedAction
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R267ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r267", "elite_soldier"], ["excel_r031"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r267")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(3, 4), Position(4, 3)
        ally.max_health = ally.current_hp = 20
        enemy.max_health = enemy.current_hp = 20
        actor.current_hp = 1
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def settle(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_exact_kit_and_public_roster(self):
        actor = create_hero("excel_r267", 1)
        self.assertEqual({"pierce", "shensu", "fly_leap", "skeleton_explosion", "protection",
                          "chain_pull", "skeleton_soul_explosion", "skeleton_evil_sword",
                          "skeleton_bone_punch"}, set(actor.skill_map()))
        self.assertEqual(["孤立白骨", "白骨额外飞越", "白骨死亡归来"],
                         [trait.name for trait in actor.traits])
        self.assertTrue(any(item["code"] == "excel_r267" for item in list_heroes()))

    def test_formal_explosion_hits_both_teams_and_rechecks_ring(self):
        battle, actor, ally, enemy = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "skeleton_explosion"})
        self.settle(battle)
        self.assertLess(ally.current_hp, 20)
        self.assertLess(enemy.current_hp, 20)
        self.assertTrue(any("等待玩家 2 的连锁响应" in line for line in battle.logs))
        self.assertFalse(actor.get_skill("skeleton_explosion").can_use(battle, actor)[0])

    def test_soul_explosion_pays_half_hp_and_passive_reaction_locks_skills(self):
        battle, actor, ally, enemy = self.board()
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "skeleton_soul_explosion"})
        self.settle(battle)
        self.assertEqual(0.5, actor.current_hp)
        self.assertLess(enemy.current_hp, 20)
        soul = actor.get_skill("skeleton_soul_explosion")
        passive = next(skill for skill in enemy.skills if skill.timing == "passive") if any(
            skill.timing == "passive" for skill in enemy.skills) else None
        if passive is None:
            from wujiang.tactical.engine.core import Skill
            passive = Skill("r267_probe_passive", "探针被动", "", timing="passive")
            enemy.skills.append(passive.bind(enemy))
        source = QueuedAction("skill_effect", actor.unit_id, "魂爆", 1,
                              {"effect_code": soul.code}, source_player_id=1)
        reaction = QueuedAction("reaction_skill", enemy.unit_id, passive.name, 2,
                                {"action_code": passive.code}, source_player_id=2)
        soul.on_chain_reaction_resolved(battle, source, reaction)
        lock = enemy.get_status("魂爆封技")
        self.assertIsNotNone(lock)
        self.assertTrue(lock.blocks_skill_use(battle, enemy, passive)[0])

    def test_formal_passive_reaction_resolves_then_locks_this_turn(self):
        battle, actor, _, enemy = self.board()
        before_mana = enemy.current_mana
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "skeleton_soul_explosion"})
        self.assertEqual(enemy.unit_id, battle.pending_chain.current_unit_id())
        battle.perform_action({"type": "chain_react", "unit_id": enemy.unit_id,
                               "action_code": "natsume_wind_wall",
                               "target_unit_ids": [enemy.unit_id]})
        self.settle(battle)
        self.assertEqual(before_mana - 1, enemy.current_mana)
        self.assertEqual(20, enemy.current_hp)
        self.assertIsNotNone(enemy.get_status("魂爆封技"))
        self.assertFalse(enemy.get_skill("natsume_wind_wall").can_use(battle, enemy)[0])

    def test_isolation_speed_stealth_and_recovery(self):
        battle, actor, ally, enemy = self.board()
        trait = actor.traits[0]
        self.assertEqual(3, actor.stat("speed"))
        enemy.position = Position(9, 9)
        trait.refresh_stealth(battle)
        self.assertEqual(4, actor.stat("speed"))
        self.assertTrue(actor.is_stealthed())
        actor.current_hp, actor.current_mana = 0.5, 0
        trait.on_owner_turn_start(battle)
        self.assertGreater(actor.current_hp, 0.5)
        self.assertEqual(1, actor.current_mana)
        intruder = create_hero("elite_soldier", 2)
        battle.add_unit(intruder, Position(4, 3))
        self.assertFalse(actor.is_stealthed())
        self.assertEqual(3, actor.stat("speed"))

    def test_preview_and_three_ai_routes(self):
        battle, actor, ally, enemy = self.board()
        ally.position = Position(9, 9)
        enemy.base_stats.defense = 1
        for code in ("skeleton_explosion", "skeleton_soul_explosion"):
            action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                          if item.get("code") == code)
            self.assertFalse(action["preview"]["requires_target"])
            self.assertIn(enemy.unit_id, action["preview"]["target_unit_ids"])
            candidates = build_skill_candidates(battle, actor, action,
                                                difficulty_profile("standard"), instant_only=False)
            self.assertTrue(candidates)
            skill = actor.get_skill(code)
            for payload in (max(candidates, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)):
                self.assertIsNotNone(payload)
                self.assertEqual(code, payload["skill_code"])
                self.assertTrue(skill.can_use(battle, actor, payload)[0])


if __name__ == "__main__":
    unittest.main()
