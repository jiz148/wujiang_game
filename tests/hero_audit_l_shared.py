"""Shared active and reaction skills through L's registered kit."""

from pathlib import Path
import gzip
import time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from hero_audit_l_mobility import LMobility
from hero_audit_raider_shared import RaiderShared
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LShared(LMobility):
    compare = GreatGodChoices.compare

    def unspent_haste_expires(self):
        battle, actor, _ = self.duel()
        base_distance = actor.normal_move_distance()
        actor.current_mana = 2
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'shensu'}
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((actor.current_mana, actor.normal_move_distance()), (1, base_distance + 3))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual(actor.normal_move_distance(), base_distance)
        self.assertFalse(actor.has_status('神速'))
        self.advance(battle, actor)
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((actor.current_mana, actor.normal_move_distance()), (0, base_distance + 3))

    def shensu_reaches_a_kill(self):
        actor, enemy = create_hero('excel_r151', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 4, 4), (enemy, 11, 4)], (actor, enemy))
        actor.current_mana = 1
        enemy.current_hp = 0.125
        base_distance, origin = actor.normal_move_distance(), actor.position
        destination = core.Position(10, 4)
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'shensu'}
        move = {'type': 'move', 'unit_id': actor.unit_id, **destination.to_dict()}
        with self.assertRaises(core.ActionError):
            battle.perform_action(move)

        def play(board, choice):
            source = board.get_unit(actor.unit_id)
            board.perform_action(choice)
            self.settle(board)
            self.assertEqual((source.current_mana, source.position, source.normal_move_actions_used), (0, origin, 0))
            self.assertEqual(source.normal_move_distance(), base_distance + 3)
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                board.perform_action(cast)
            self.assertEqual(source.current_mana, 1)
            board.perform_action(move)
            self.settle(board)
            self.assertFalse(source.has_status('神速'))
            self.assertEqual((source.position, source.normal_move_distance()), (destination, base_distance))
            wall, cpu = time.perf_counter(), time.process_time()
            attack = {'type': 'attack', 'unit_id': source.unit_id, 'target_unit_id': enemy.unit_id}
            board.perform_action(attack)
            self.settle(board)
            sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            self.assertNotIn(enemy.unit_id, board.units)
            self.assertEqual((source.stat('speed'), source.current_mana), (base_distance + 1, 3))
            if board is battle:
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                    verified_components=['LKillGrowth'], samples_wall_cpu_ms=[sample], action=attack,
                    selection='普通攻击实际击毁真武将，伤害回一魔、击破另回一魔且永久速+1'))
            return dict(landing=source.position.to_dict(), speed=source.stat('speed'), mana=source.current_mana)

        self.compare(battle, actor, '敌将残血且普通移动够不到，可用神速增加三格后击破', cast, play)

    def stealth_avoids_fatal_attack(self):
        actor, enemy = create_hero('excel_r151', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 4, 3), (enemy, 7, 4)], (actor, enemy))
        actor.current_hp, actor.current_mana = 0.125, 3
        enemy.base_stats.attack, enemy.base_stats.attack_range = 10, 3
        enemy.base_attack_actions_per_turn = 3
        battle.perform_action({'type': 'move', 'unit_id': actor.unit_id, 'x': 4, 'y': 4})
        self.settle(battle)
        cast = {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'stealth'}

        def play(board, choice):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            RaiderShared.hide(self, board, source, target, choice)
            return dict(still_alive=source.alive, visible_after_attack=not source.is_stealthed())

        self.compare(battle, actor, 'L已移动，当前攻击不到弓敌，放弃隐身则下一轮被致命普攻', cast, play)
        baseline = self.restore_board()
        baseline.perform_action({'type': 'end_turn'})
        self.settle(baseline)
        attack = {'type': 'attack', 'unit_id': enemy.unit_id, 'target_unit_id': actor.unit_id}
        baseline.perform_action(attack)
        baseline.perform_action({'type': 'chain_react', 'unit_id': actor.unit_id, 'action_code': 'protection'})
        self.settle(baseline)
        for _ in range(2):
            baseline.perform_action(attack)
            self.settle(baseline)
        self.assertNotIn(actor.unit_id, baseline.units)
        skill_break = self.restore_board()
        source = skill_break.get_unit(actor.unit_id)
        skill_break.perform_action(cast)
        self.settle(skill_break)
        self.assertTrue(source.is_stealthed())
        skill_break.perform_action({'type': 'skill', 'unit_id': source.unit_id, 'skill_code': 'shensu'})
        self.settle(skill_break)
        self.assertFalse(source.is_stealthed())

    @staticmethod
    def restore_board():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def protection_under_fatal_attack(self):
        actor, enemy = create_hero('excel_r151', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 4, 4), (enemy, 7, 4)], (enemy, actor))
        actor.current_hp, actor.current_mana = 0.125, 1
        enemy.base_stats.attack, enemy.base_stats.attack_range = 10, 3
        battle.perform_action({'type': 'attack', 'unit_id': enemy.unit_id, 'target_unit_id': actor.unit_id})
        self.save_board(battle, actor, '对手已正式宣布三格外致命普攻，L能保护或格挡，超范围不能反击')
        self.settle(battle)
        self.assertFalse(actor.alive)
        controls = {'type': 'chain_react', 'unit_id': actor.unit_id, 'action_code': 'protection'}
        actions = {'manual': controls}
        for mode in ('manual', 'standard'):
            board = self.restore_board()
            source = board.get_unit(actor.unit_id)
            options = board.reaction_snapshot_for(source)['actions']
            if mode == 'standard':
                actions[mode] = ai.choose_chain_reaction(board, source, options, 'standard')
            choice = actions[mode]
            atomic_json(Path('outcome.json'), actions)
            self.assertEqual(choice.get('action_code'), 'protection')
            board.perform_action(choice)
            self.settle(board)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields), (0.125, 0, 1))
            board.perform_action({'type': 'end_turn'})
            self.settle(board)
            self.assertEqual(source.protection_shields, 0)

    def block_and_counter_under_fatal_attack(self):
        battle, actor, enemy = self.duel(enemy_first=True)
        actor.current_hp, actor.current_mana = 0.4, 0
        enemy.current_hp = 0.125
        enemy.base_stats.attack = actor.stat('defense')
        battle.perform_action({'type': 'attack', 'unit_id': enemy.unit_id, 'target_unit_id': actor.unit_id})
        self.save_board(battle, actor, '对手近身残血；零魔格挡可存活，反击可能直接阻断来袭')
        self.settle(battle)
        self.assertFalse(actor.alive)
        record = {}
        for mode in ('block', 'counter', 'standard'):
            board = self.restore_board()
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            options = board.reaction_snapshot_for(source)['actions']
            wall, cpu = time.perf_counter(), time.process_time()
            choice = (ai.choose_chain_reaction(board, source, options, 'standard') if mode == 'standard'
                      else {'type': 'chain_react', 'unit_id': source.unit_id, 'action_code': mode})
            self.assertIn(choice.get('action_code'), ('block', 'counter'))
            board.perform_action(choice)
            self.settle(board)
            sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            self.assertTrue(source.alive)
            self.assertFalse(source.has_status('格挡'))
            if choice['action_code'] == 'counter':
                self.assertFalse(target.alive)
                self.assertEqual((source.current_hp, source.current_mana), (0.4, 2))
            else:
                self.assertTrue(target.alive)
                self.assertAlmostEqual(source.current_hp, 0.15)
                self.assertEqual(source.current_mana, 1)
            record[mode] = dict(action=choice, hp=source.current_hp, mana=source.current_mana, attacker_alive=target.alive)
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
            verified_components=['BlockCounterTrait'], samples_wall_cpu_ms=[sample], selection='标准AI格挡或反击并结算',
            action=record['standard']['action']))
