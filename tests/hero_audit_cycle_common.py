"""三轮车人的通用技能和正式落点查询。"""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class CycleCommonAudit(MirrorCommonAudit):
    @staticmethod
    def walk(unit, x, y):
        return dict(type='move', unit_id=unit.unit_id, x=x, y=y)

    @staticmethod
    def attack(source, target):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id)

    def pierce_can_remove_two_targets_without_earning_an_extra_move(self):
        rider = create_hero('excel_r198', 1)
        near, far, shielded = [create_hero('bard', 2) for _ in range(3)]
        board = self.make_board([(rider, 5, 5), (near, 6, 5), (far, 7, 5), (shielded, 5, 7)],
                                (rider, shielded))
        rider.current_mana = 3
        for target in (near, far, shielded):
            target.current_hp, target.current_mana, target.base_stats.defense = 0.25, 0, 2
        shielded.shields = 1
        control = self.skill(rider, 'pierce', cells=[near.position.to_dict(), far.position.to_dict()])
        second = self.skill(rider, 'pierce', cells=[dict(x=5, y=6), dict(x=5, y=7)])
        self.assertIn(near.unit_id, board.basic_attack_target_ids_for_payload(rider))
        self.assertNotIn(far.unit_id, board.basic_attack_target_ids_for_payload(rider))

        def play(world, command):
            source, guard = world.get_unit(rider.unit_id), world.get_unit(shielded.unit_id)
            movement = source.normal_move_actions_per_turn()
            skill = source.get_skill('pierce')
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, (near.unit_id, far.unit_id))
            self.play(world, command)
            self.assertNotIn(near.unit_id, world.units)
            self.assertNotIn(far.unit_id, world.units)
            self.assertEqual((source.current_mana, source.attacks_used, source.normal_move_actions_per_turn()),
                             (1.5, 0, movement))
            self.play(world, second)
            self.assertEqual((guard.total_shields(), guard.current_hp, source.current_mana, skill.uses_this_turn),
                             (0, 0.25, 0, 2))
            source.gain_mana(1.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(second)
            self.advance(world, source)
            self.assertEqual(skill.uses_this_turn, 0)
            source.current_mana = 1
            with self.assertRaises(core.ActionError):
                world.perform_action(second)
            source.current_mana = 1.5
            self.play(world, second)
            self.assertNotIn(guard.unit_id, world.units)
            return dict(double_break=[near.unit_id, far.unit_id], defender_lost_shield=True, earned_movement=0)

        self.compare(board, rider, '两个相邻直线敌人可同时被穿刺击破；普通攻击只及近敌', control, play)

    def shensu_reaches_the_first_attack_and_leaves_a_regular_second_move(self):
        rider, enemy = create_hero('excel_r198', 1), create_hero('bard', 2)
        start, landing = core.Position(2, 5), core.Position(10, 5)
        board = self.make_board([(rider, start.x, start.y), (enemy, 11, 5)], (rider, enemy))
        rider.current_mana, enemy.current_hp, enemy.current_mana = 1, 0.25, 0
        enemy.base_stats.defense = 2
        board.blocked_cells.update((x, y) for x in range(1, 13) for y in (4, 6))
        rider.get_skill('summon_bicycle').cooldown_remaining = 1
        self.assertNotIn(landing, board.reachable_positions(rider, max_distance=rider.normal_move_distance()))
        control = self.skill(rider, 'shensu')

        def play(world, command):
            source, target = world.get_unit(rider.unit_id), world.get_unit(enemy.unit_id)
            self.play(world, command)
            self.assertEqual((source.position, source.current_mana, source.normal_move_distance(),
                              source.normal_move_actions_used), (start, 0, 8, 0))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.play(world, self.walk(source, landing.x, landing.y))
            self.assertEqual((source.position, source.normal_move_distance(), source.normal_move_actions_used),
                             (landing, 5, 1))
            self.assertFalse(source.has_status('神速'))
            with self.assertRaises(core.ActionError):
                world.perform_action(control)
            self.play(world, self.attack(source, target))
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual(source.normal_move_actions_per_turn(), 2)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.walk(source, 4, 5))
            self.play(world, self.walk(source, 5, 5))
            self.assertEqual((source.position, source.normal_move_actions_used), (core.Position(5, 5), 2))
            return dict(target=target.unit_id, first_move=8, extra_move=5, crossing=source.position.to_dict())

        self.compare(board, rider, '敌人离起点九格，二轮车冷却中，仅神速能本轮首次接敌击破', control, play)
        unused = self.restore()
        source = unused.get_unit(rider.unit_id)
        self.play(unused, control)
        self.assertTrue(source.has_status('神速'))
        self.play(unused, {'type': 'end_turn'})
        self.assertFalse(source.has_status('神速'))

    def evasion_preserves_life_and_is_limited_to_two_responses(self):
        rider, enemy = create_hero('excel_r198', 1), create_hero('bard', 2)
        origin, escape = core.Position(5, 5), core.Position(5, 6)
        board = self.make_board([(rider, 5, 5), (enemy, 6, 5)], (enemy, rider))
        rider.current_hp, rider.current_mana = 0.5, 2
        enemy.base_stats.attack, enemy.base_attack_actions_per_turn, enemy.current_mana = 10, 3, 0
        board.blocked_cells.update({(4, 4), (4, 5), (4, 6), (5, 4), (6, 4), (6, 6)})
        incoming = self.attack(enemy, rider)
        board.perform_action(incoming)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), rider.unit_id)
        self.assertEqual(rider.get_skill('evasion').chain_speed, 2)
        self.save_board(board, rider, '致命普攻已挂起，仅有一个能离开旧格的南侧安全格')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(rider.unit_id, skipped.units)

        def response(actor, cell):
            return dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', **cell.to_dict())

        def first(world, command):
            actor = world.get_unit(rider.unit_id)
            self.play(world, command)
            self.assertEqual((actor.position, actor.current_hp, actor.current_mana, actor.normal_move_actions_used),
                             (escape, 0.5, 1.5, 0))
            return dict(position=actor.position.to_dict(), hp=actor.current_hp, mana=actor.current_mana)

        for invalid in (origin, enemy.position, core.Position(4, 5), core.Position(5, 7)):
            with self.assertRaises(core.ActionError):
                board.perform_action(response(rider, invalid))
        manual = first(board, response(rider, escape))
        board.perform_action(incoming)
        self.play(board, response(rider, origin))
        evasion = rider.get_skill('evasion')
        self.assertEqual((rider.current_hp, rider.current_mana, evasion.uses_this_turn), (0.5, 1, 2))
        enemy.base_stats.attack = 1
        board.perform_action(incoming)
        self.assertNotIn('evasion', {action['action_code'] for action in board.reaction_snapshot_for(rider)['actions']})
        self.settle(board)
        self.assertLess(rider.current_hp, 0.5)
        self.advance(board, enemy)
        self.assertEqual(evasion.uses_this_turn, 0)
        trial = self.restore()
        actor = trial.get_unit(rider.unit_id)
        choice = ai.choose_chain_reaction(trial, actor, trial.reaction_snapshot_for(actor)['actions'], 'standard')
        atomic_json(Path('outcome.json'), dict(manual=manual, skipped_survives=False, standard_choice=choice))
        actual = first(trial, choice)
        self.assertEqual(actual, manual)
        atomic_json(Path('outcome.json'), dict(manual=manual, skipped_survives=False, standard_choice=choice,
                    standard_result=actual))

    def summon_planning_queries_leave_live_ids_and_resources_unchanged(self):
        rider, enemy = create_hero('excel_r198', 1), create_hero('bard', 2)
        board = self.make_board([(rider, 5, 5), (enemy, 6, 5)], (rider, enemy))
        rider.current_mana = 0
        skill = rider.get_skill('summon_bicycle')
        before = base._unit_counter.peek()
        self.assertTrue(skill.preview(board, rider)['cells'])
        self.assertEqual(base._unit_counter.peek(), before)
        forbidden = self.skill(rider, skill.code, **enemy.position.to_dict())
        self.assertFalse(skill.can_use(board, rider, forbidden)[0])
        with self.assertRaises(core.ActionError):
            board.perform_action(forbidden)
        self.assertIsNone(board.pending_chain)
        self.assertEqual((skill.uses_this_battle, skill.cooldown_remaining, rider.current_mana), (0, 0, 0))
        blocked = {(x, y) for x in range(4, 7) for y in range(4, 7)
                   if (x, y) not in {(5, 5), (6, 5)}}
        board.blocked_cells.update(blocked)
        self.assertFalse(skill.can_use(board, rider)[0])
        self.assertEqual(skill.preview(board, rider)['cells'], [])
        board.blocked_cells.difference_update(blocked)
        self.play(board, self.skill(rider, skill.code, x=5, y=6))
        bike, = [unit for unit in board.all_units() if unit.hero_code == 'bicycle_rider']
        self.assertEqual(bike.unit_id, f'bicycle_rider-{before}')
        self.advance(board, rider)
        child = bike.get_skill('summon_unicycle')
        before_child = base._unit_counter.peek()
        self.assertTrue(child.preview(board, bike)['cells'])
        self.assertEqual(base._unit_counter.peek(), before_child)
        self.assertFalse(child.can_use(board, bike, self.skill(bike, child.code, x=15, y=15))[0])
        self.play(board, self.skill(bike, child.code, x=5, y=7))
        single, = [unit for unit in board.all_units() if unit.hero_code == 'unicycle_rider']
        self.assertEqual(single.unit_id, f'unicycle_rider-{before_child}')
