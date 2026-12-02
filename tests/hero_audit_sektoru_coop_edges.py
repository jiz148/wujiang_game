"""R193's actual owner-slot cooperation and formation with scarce legal cells."""
from pathlib import Path

from hero_audit_sektoru_cooperation import SektoruCooperationAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SektoruCoopEdges(SektoruCooperationAudit):
    def skip_chain_to_choice(self, board):
        for _ in range(32):
            if board.pending_chain is None or board.pending_damage_choice is not None:
                return board.pending_damage_choice
            board.perform_action({'type': 'chain_skip'})
        self.fail('连锁没有推进到下一步正式选择。')

    def settle(self, board):
        self.assertIsNone(self.skip_chain_to_choice(board))

    @staticmethod
    def ring(center):
        return {(center.x + dx, center.y + dy)
                for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy}

    def clock(self, owner):
        status = owner.get_status('塞克托鲁协同增益')
        return (*self.stats(owner), status.duration if status is not None else None)

    def two_owner_slot_rotations_refresh_cap_without_stacking_or_free_current_mana(self):
        owner, helper, enemy = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r192', 1), ('bard', 2)))
        original, partner = core.Position(4, 4), core.Position(5, 4)
        board = self.make_board([(owner, 4, 4), (helper, 5, 4), (enemy, 11, 4)],
                                (owner, enemy, helper))
        owner.current_mana = 5
        helper.current_hp = helper.max_health = 4
        helper.base_stats.defense, helper.current_mana = 2, 0
        # Both anchors are valid for the mutual swap. Their other adjacent cells
        # are blocked so the formation cannot interrupt this clock isolation.
        board.blocked_cells.update((self.ring(original) | self.ring(partner)) - {(4, 4), (5, 4)})
        self.save_board(board, owner, '塞克托鲁在连续两个本人回合实伤安德鲁，由友军战斗轮转搬运本人。')
        wave = owner.get_skill('water_wave_cannon')

        def cast_and_rotate(cells, landing, damage):
            action = self.skill(owner, wave.code, cells=[dict(x=x, y=y) for x, y in cells])
            current_mana, helper_hp = owner.current_mana, helper.current_hp
            self.assertEqual(board.build_queued_action(action).target_unit_ids, [helper.unit_id])
            board.perform_action(action)
            prompt = self.skip_chain_to_choice(board)
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['damage']),
                             ('rotation', helper.unit_id, damage))
            self.assertIn(owner.unit_id, prompt['options'])
            choice = dict(type='damage_choice', unit_id=helper.unit_id, target_unit_id=owner.unit_id)
            self.play(board, choice)
            self.assertEqual((owner.position, helper.current_hp), (landing, helper_hp - damage))
            self.assertEqual((owner.current_mana, wave.uses_this_turn), (current_mana - 2, 1))
            return dict(action=action, choice=choice, position=owner.position.to_dict(),
                        helper_hp=helper.current_hp, clock=self.clock(owner))

        before = self.clock(owner)
        first = cast_and_rotate([(5, 4), (5, 5), (6, 4), (6, 5)], partner, 0.5)
        self.advance(board, enemy)
        first_own_end = self.clock(owner)
        self.advance(board, owner)
        next_own_start = self.clock(owner)
        second = cast_and_rotate([(3, 4), (3, 5), (4, 4), (4, 5)], original, 1)
        self.advance(board, enemy)
        second_own_end = self.clock(owner)
        self.advance(board, owner)
        refreshed_own_start = self.clock(owner)
        owner.gain_mana(10)
        full = self.clock(owner)
        self.advance(board, enemy)
        expired = self.clock(owner)
        atomic_json(Path('outcome.json'), dict(
            before=before, first=first, first_own_end=first_own_end, next_own_start=next_own_start,
            second=second, second_own_end=second_own_end, refreshed_own_start=refreshed_own_start,
            full=full, expired=expired))
        self.assertEqual((before, first['clock'], first_own_end, next_own_start),
                         ((2, 5, 5, 0, None), (3, 6, 3, 1, 2), (3, 6, 3, 1, 1), (3, 6, 4, 1, 1)))
        self.assertEqual((second['clock'], second_own_end, refreshed_own_start),
                         ((3, 6, 2, 1, 2), (3, 6, 2, 1, 1), (3, 6, 3, 1, 1)))
        self.assertEqual((full, expired), ((3, 6, 6, 1, 1), (2, 5, 5, 0, None)))

    def allied_gale_keeps_buff_and_reset_with_zero_or_one_legal_ring_cell(self):
        initial, owner, ally, donor, foe, gale = self.signed_gale_board()
        self.save_board(initial, owner, '同一正式暴风棋局封闭零或一处合法空落点，验证布阵退化。')
        owner_id, ally_id, donor_id, foe_id = (unit.unit_id for unit in (owner, ally, donor, foe))
        center, open_cell = core.Position(7, 6), core.Position(8, 6)
        observed = {}
        for count in (0, 1):
            board = self.restore()
            subject, friend, carrier, enemy = (board.get_unit(uid) for uid in (owner_id, ally_id, donor_id, foe_id))
            available = {(open_cell.x, open_cell.y)} if count else set()
            board.blocked_cells.update(self.ring(center) - available)
            before = self.clock(subject)
            before_log = len(board.logs)
            soul = subject.get_skill('gladiator_soul')
            self.assertEqual(soul.uses_this_battle, 1)
            board.perform_action(gale)
            prompt = self.skip_chain_to_choice(board)
            options = list(prompt['options']) if prompt is not None else []
            choice = None
            if count:
                self.assertIsNotNone(prompt)
                self.assertEqual((prompt['kind'], prompt['action_name'], prompt['event_index']),
                                 ('formation', '剑斗布阵第1位', 0))
                self.assertTrue(all(option.endswith('@8,6') for option in options))
                choice = f'{ally_id}@8,6'
                self.assertIn(choice, options)
                self.play(board, dict(type='damage_choice', unit_id=owner_id, target_unit_id=choice))
            self.assertIsNone(board.pending_damage_choice)
            self.assertIsNone(board.pending_chain)
            placed = [line for line in board.logs[before_log:] if '布置到' in line]
            after = self.clock(subject)
            observed[count] = dict(action=gale, options=options, choice=choice, placement_log=placed,
                                   before=before, after=after, soul_uses=soul.uses_this_battle,
                                   owner=subject.position.to_dict(), ally=friend.position.to_dict(),
                                   carrier=carrier.position.to_dict(), foe=enemy.position.to_dict())
            atomic_json(Path('outcome.json'), observed)
            self.assertEqual((subject.position, carrier.position, enemy.position),
                             (center, core.Position(3, 6), core.Position(12, 7)))
            self.assertEqual((friend.position, len(placed)), (open_cell if count else core.Position(4, 6), count))
            self.assertEqual((before, after, soul.uses_this_battle),
                             ((2, 5, 1, 0, None), (3, 6, 1, 1, 1), 0))
