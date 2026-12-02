"""Real allied and hostile displacement around R195's own turn boundary."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BestiariCooperationAudit(MirrorCommonAudit):
    def state(self, unit):
        return dict(position=unit.position.to_dict(), capacity=unit.max_mana(), mana=unit.current_mana,
                    moves=unit.normal_move_actions_per_turn(), used=unit.normal_move_actions_used,
                    effects=sum(status.name == '剑斗双移' for status in unit.statuses))

    @staticmethod
    def walk(unit, x, y):
        return dict(type='move', unit_id=unit.unit_id, x=x, y=y)

    def legal_ally_moves_grant_permanent_mana_but_only_two_next_turn_actions(self):
        owner, donor, other, enemy = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('excel_r195', 1), ('excel_r304', 1), ('excel_r304', 2)))
        board = self.make_board([(owner, 3, 6), (donor, 7, 6), (other, 10, 6), (enemy, 11, 7)],
                                (donor, other, owner, enemy))
        owner.current_mana = 2
        self.assertEqual(self.state(owner), dict(position=dict(x=3, y=6), capacity=4, mana=2,
                         moves=1, used=0, effects=0))
        first = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                           cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        self.save_board(board, owner, '30单位，其他队友空线暴风和真正柳影交换先后移动本体。')
        wall, cpu = perf_counter(), process_time()
        self.play(board, first)
        sample = [[(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]]
        state1 = self.state(owner)
        self.advance(board, other)
        second = self.skill(other, 'exchange', target_unit_id=owner.unit_id)
        self.play(board, second)
        state2 = self.state(owner)
        self.advance(board, owner)
        self.assertEqual(self.state(owner), state2)
        self.play(board, self.walk(owner, 11, 5))
        self.play(board, self.walk(owner, 11, 4))
        moved = self.state(owner)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(owner, 11, 3))
        self.advance(board, enemy)
        expired = self.state(owner)
        hostile = self.skill(enemy, 'exchange', target_unit_id=owner.unit_id)
        self.play(board, hostile)
        forced = self.state(owner)
        self.advance(board, owner)
        self.play(board, self.walk(owner, 10, 7))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(owner, 10, 8))
        atomic_json(Path('outcome.json'), dict(first=first, second=second, hostile=hostile,
                    after_allied=[state1, state2], moved=moved, expired=expired, hostile_outcome=forced,
                    later=self.state(owner)))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                     seed=self.audit_spec['seed'], candidates=1, action=first, samples_wall_cpu_ms=sample,
                     selection='正式空线暴风换位时实际授予双移动及魔', verified_components=['GladiatorMovedByAllyTrait']))
        self.assertEqual(state1, dict(position=dict(x=7, y=6), capacity=5, mana=3, moves=2, used=0, effects=1))
        self.assertEqual(state2, dict(position=dict(x=10, y=6), capacity=6, mana=4, moves=2, used=0, effects=1))
        self.assertEqual(moved, state2 | dict(position=dict(x=11, y=4), used=2))
        self.assertEqual((expired['moves'], expired['effects'], expired['capacity'], expired['mana']), (1, 0, 6, 4))
        self.assertEqual(forced, expired | dict(position=dict(x=11, y=7)))
        self.assertEqual(self.state(owner), forced | dict(position=dict(x=10, y=7), used=1))

    def ally_rotation_during_own_slot_opens_one_more_move_without_restoring_spent_moves(self):
        owner, donor, enemy = (create_hero(code, side) for code, side in (
            ('excel_r195', 1), ('excel_r192', 1), ('bard', 2)))
        board = self.make_board([(owner, 4, 4), (donor, 5, 5), (enemy, 11, 6)], (owner, enemy, donor))
        owner.current_mana = 3
        donor.current_hp = donor.max_health = 6
        donor.base_stats.defense, donor.current_mana, donor.shields = 2, 0, 0
        self.play(board, self.walk(owner, 4, 5))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(owner, 5, 4))

        def rotate(cells, landing):
            attack = self.skill(owner, 'pierce', cells=[dict(x=x, y=y) for x, y in cells])
            hp = donor.current_hp
            board.perform_action(attack)
            while board.pending_chain is not None and board.pending_damage_choice is None:
                board.perform_action({'type': 'chain_skip'})
            choice = board.pending_damage_choice
            self.assertIsNotNone(choice)
            self.assertEqual((choice['kind'], choice['unit_id']), ('rotation', donor.unit_id))
            self.assertIn(owner.unit_id, choice['options'])
            self.play(board, dict(type='damage_choice', unit_id=donor.unit_id, target_unit_id=owner.unit_id))
            self.assertEqual(owner.position, landing)
            self.assertEqual(donor.current_hp, hp - 1)
            return self.state(owner)

        first = rotate(((5, 5), (6, 5)), core.Position(5, 5))
        self.play(board, self.walk(owner, 5, 4))
        second = rotate(((4, 5), (3, 6)), core.Position(4, 5))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(owner, 4, 6))
        self.advance(board, owner)
        next_slot = self.state(owner)
        atomic_json(Path('outcome.json'), dict(first=first, second=second, next_slot=next_slot))
        self.assertEqual(first, dict(position=dict(x=5, y=5), capacity=5, mana=2.5, moves=2, used=1, effects=1))
        self.assertEqual(second, dict(position=dict(x=4, y=5), capacity=6, mana=2, moves=2, used=2, effects=1))
        self.assertEqual(next_slot, second | dict(moves=1, used=0, effects=0))
