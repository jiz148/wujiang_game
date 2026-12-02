"""R151 attack earnings, move limits and actual reaction boundaries."""

from pathlib import Path
import time

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class LMobility(GoldHornAudit):
    def duel(self, *, enemy_first=False):
        actor, enemy = create_hero('excel_r151', 1), create_hero('bard', 2)
        order = (enemy, actor) if enemy_first else (actor, enemy)
        battle = self.make_board([(actor, 4, 4), (enemy, 5, 4)], order)
        for unit in (actor, enemy):
            unit.max_health = unit.current_hp = 12
        enemy.base_stats.defense = 1
        return battle, actor, enemy

    def counter_ends_with_current_turn(self):
        battle, actor, enemy = self.duel(enemy_first=True)
        base_moves = actor.normal_move_actions_per_turn()
        actor.current_mana = 0
        enemy.base_stats.attack = 4
        incoming = {'type': 'attack', 'unit_id': enemy.unit_id, 'target_unit_id': actor.unit_id}
        battle.perform_action(incoming)
        counter = {'type': 'chain_react', 'unit_id': actor.unit_id, 'action_code': 'counter'}
        self.assertIn('counter', [option['action_code'] for option in battle.reaction_snapshot_for(actor)['actions']])
        battle.perform_action(counter)
        self.settle(battle)
        self.assertLess(enemy.current_hp, 12)
        self.assertLess(actor.current_hp, 12)
        self.assertEqual(actor.current_mana, 2)
        self.assertEqual(actor.attacks_used, 0)
        self.assertEqual(actor.normal_move_actions_per_turn(), base_moves + 1)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual(actor.normal_move_actions_per_turn(), base_moves)

    def two_attacks_and_three_moves(self):
        battle, actor, enemy = self.duel()
        self.assertEqual(actor.attack_actions_per_turn(), 2)
        actor.current_mana = 0
        enemy.shields = 1
        attack = {'type': 'attack', 'unit_id': actor.unit_id, 'target_unit_id': enemy.unit_id}

        def move(x, y):
            battle.perform_action({'type': 'move', 'unit_id': actor.unit_id, 'x': x, 'y': y})
            self.settle(battle)

        move(4, 3)
        with self.assertRaises(core.ActionError):
            move(5, 3)
        battle.perform_action(attack)
        self.settle(battle)
        self.assertEqual((enemy.current_hp, enemy.total_shields(), actor.current_mana), (12, 0, 0))
        move(5, 3)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(attack)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual((actor.attacks_used, actor.current_mana), (2, 1))
        self.assertLess(enemy.current_hp, 12)
        with self.assertRaises(core.ActionError):
            battle.perform_action(attack)
        move(6, 3)
        self.assertEqual((actor.position, actor.normal_move_actions_used), (core.Position(6, 3), 3))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, actor)
        self.assertEqual((actor.normal_move_actions_per_turn(), actor.normal_move_actions_used, actor.attacks_used), (1, 0, 0))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            verified_components=['AttackCountTrait', 'LAttackMobility', 'LDamageMana'], samples_wall_cpu_ms=[sample],
            selection='第二次正式普攻实伤回一魔，并取得本轮第三次普通移动', action=attack))
