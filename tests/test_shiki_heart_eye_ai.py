"""Heart Eye should create a finishing attack during the current turn."""

import unittest

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai import choose_turn_bundle_action as standard
from wujiang.tactical.rooms.simple_ai import choose_turn_bundle_action as simple
from wujiang.tactical.rooms.tendency.decide import choose_turn_bundle_action as tendency


MOVE = "shiki_heart_eye_move"
SEAL = "shiki_heart_eye_seal"


class ShikiHeartEyeAITests(unittest.TestCase):
    @staticmethod
    def duel():
        battle = Battle(width=9, height=9)
        actor, target = create_hero("excel_r079", 1), create_hero("excel_r099", 2)
        battle.add_unit(actor, Position(2, 2))
        battle.add_unit(target, Position(4, 2))
        battle.configure_turn_order([actor.unit_id, target.unit_id])
        battle.start_battle()
        actor.current_mana = target.current_mana = 0
        actor.normal_move_actions_used = 1
        actor.get_skill("shiki_death_eye").cooldown_remaining = 2
        actor.get_skill("zero_dash").uses_this_turn = 1
        return battle, actor, target

    def test_keep_ultimate_when_no_finishing_attack(self):
        for pick in (standard, simple, tendency):
            for reason in ("spent", "forbidden", "cannot_kill", "immune", "shield", "summon", "retreat"):
                with self.subTest(route=pick.__module__, reason=reason):
                    battle, actor, enemy = self.duel()
                    if reason == "spent":
                        actor.attacks_used = 1
                    elif reason == "forbidden":
                        actor.cannot_attack = True
                    elif reason == "cannot_kill":
                        enemy.current_hp = enemy.max_health = 2
                    elif reason == "immune":
                        enemy.physical_immunity = True
                    elif reason == "shield":
                        enemy.shields = 1
                    elif reason == "summon":
                        enemy.is_summon = True
                    elif reason == "retreat":
                        actor.attacks_used = 1
                        enemy.position = Position(3, 2)
                        enemy.base_stats.attack = 10
                    payload, _ = pick(battle, [actor], "standard")
                    self.assertNotIn(payload.get("skill_code"), (MOVE, SEAL))

    def test_walk_if_possible_otherwise_move_one_cell_and_finish(self):
        for pick in (standard, simple, tendency):
            for can_walk in (True, False):
                with self.subTest(route=pick.__module__, can_walk=can_walk):
                    battle, actor, enemy = self.duel()
                    actor.normal_move_actions_used = 0 if can_walk else 1
                    payload, _ = pick(battle, [actor], "standard")
                    self.assertEqual(actor.position, Position(2, 2))
                    if can_walk:
                        self.assertEqual(payload["type"], "move")
                    else:
                        self.assertEqual(payload.get("skill_code"), MOVE)
                        self.assertEqual(payload["target_unit_id"], actor.unit_id)
                    battle.perform_action(payload)
                    self.assertEqual(actor.get_skill(SEAL).uses_this_battle, int(not can_walk))
                    followup, _ = pick(battle, [actor], "standard")
                    self.assertEqual(followup["type"], "attack")
                    self.assertEqual(followup["target_unit_id"], enemy.unit_id)
                    battle.perform_action(followup)
                    battle.perform_action(dict(type="chain_react", unit_id=enemy.unit_id, action_code="block"))
                    self.assertFalse(enemy.alive)

    def test_manual_self_displacement_still_works_after_attacking(self):
        battle, actor, _ = self.duel()
        actor.attacks_used = 1
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code=MOVE,
                                   target_unit_id=actor.unit_id, x=1, y=2))
        self.assertEqual(actor.position, Position(1, 2))
