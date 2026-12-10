"""Independent native R207 damage, seal and second-response boundaries."""

from hero_audit_kamp_choices import KampChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.kamp import KampThunderSeal
from wujiang.tactical.heroes.registry import create_hero


class KampCoreBoundaries(KampChoices):
    def native_blast_consumes_one_shield_has_two_uses_and_restarts_next_own_turn(self):
        kamp, target = (create_hero(code, side) for code, side in (('excel_r207', 1), ('bard', 2)))
        board = self.board([(kamp, 5, 5), (target, 9, 5)], (kamp, target))
        kamp.current_mana = 5
        target.current_hp = target.max_health = 12
        target.current_mana, target.base_stats.defense, target.shields = 0, 3, 1
        blast = kamp.get_skill('kamp_lightning_blast')
        cells = [dict(x=x, y=y) for y in (4, 5, 6) for x in (8, 9, 10)]
        action = self.skill(kamp, blast.code, cells=cells)
        declared = board.build_queued_action(action)
        self.assertCountEqual(declared.target_cells, [Position(cell['x'], cell['y']) for cell in cells])
        self.assertEqual(declared.target_unit_ids, [target.unit_id])
        self.play(board, action)
        self.assertEqual((kamp.current_mana, blast.uses_this_turn, target.current_hp, target.total_shields()),
                         (3, 1, 12, 0))
        self.play(board, action)
        self.assertEqual((kamp.current_mana, blast.uses_this_turn, target.current_hp), (1, 2, 11))
        kamp.current_mana = 2
        with self.assertRaises(ActionError):
            board.perform_action(action)
        self.assertEqual((kamp.current_mana, blast.uses_this_turn, target.current_hp), (2, 2, 11))
        self.advance(board, target)
        self.advance(board, kamp)
        self.assertEqual(blast.uses_this_turn, 0)
        healed_before_cast = target.current_hp
        self.play(board, action)
        self.assertEqual((kamp.current_mana, blast.uses_this_turn, target.current_hp), (1, 1, healed_before_cast - 1))
        self.evidence(real_shield_blocked=True, third_try_rejected=True, reset_cast_landed=True,
                      final_hp=target.current_hp, final_mana=kamp.current_mana)

    def native_thunder_is_shieldable_and_two_actual_sources_remain_independent(self):
        def pending(*, shield):
            first, second, target = (create_hero(code, side) for code, side in (
                ('excel_r207', 1), ('excel_r207', 1), ('bard', 2)))
            board = self.board([(first, 4, 5), (second, 8, 9), (target, 8, 5)], (first, second, target))
            target.current_hp = target.max_health = 10
            target.current_mana, target.shields = 0, shield
            self.play(board, self.skill(first, 'kamp_thunder_seal', target_unit_id=target.unit_id))
            return board, first, second, target

        board, first, second, target = pending(shield=1)
        self.assertEqual((target.current_hp, target.total_shields(), target.has_status('电闪雷鸣封锁')),
                         (10, 0, False))
        self.advance(board, second)
        self.play(board, self.skill(second, 'kamp_thunder_seal', target_unit_id=target.unit_id))
        status = target.get_status('电闪雷鸣封锁')
        self.assertEqual((status.source_id, status.duration, target.current_hp), (second.unit_id, 3, 10))
        two, first, second, target = pending(shield=0)
        self.advance(two, second)
        self.play(two, self.skill(second, 'kamp_thunder_seal', target_unit_id=target.unit_id))
        seals = [status for status in target.statuses if isinstance(status, KampThunderSeal)]
        self.assertEqual({status.source_id:status.duration for status in seals},
                         {first.unit_id:3, second.unit_id:3})
        self.evidence(ordinary_shield_blocks_actual_seal=True, unshielded_real_seal=True,
                      distinct_live_sources=len(seals))

    def native_close_double_opens_an_independent_actual_second_reaction(self):
        def branch(evade):
            kamp, target = (create_hero(code, side) for code, side in (
                ('excel_r207', 1), ('excel_r162', 2)))
            board = self.board([(kamp, 5, 5), (target, 6, 5)], (kamp, target))
            kamp.current_mana = 0
            target.current_mana, target.base_stats.defense = 0.5, 3
            target.current_hp = target.max_health = 16
            board.perform_action(self.strike(kamp, target))
            primary = board.pending_chain
            self.assertIsNotNone(primary)
            self.assertEqual((primary.current_unit_id(), primary.queued_action.action_type), (target.unit_id, 'attack'))
            board.perform_action({'type':'chain_skip'})
            second = board.pending_chain
            self.assertIsNotNone(second)
            self.assertEqual((second.current_unit_id(), second.queued_action.payload.get('effect_code')),
                             (target.unit_id, 'kamp_second_hit'))
            self.assertIn('evasion', {option.action_code for option in second.options_by_unit[target.unit_id]})
            self.assertEqual((target.current_hp, kamp.attacks_used), (15, 1))
            if evade:
                self.play(board, dict(type='chain_react', unit_id=target.unit_id,
                                      action_code='evasion', x=7, y=5))
            else:
                self.settle(board)
            return target.current_hp, target.current_mana, kamp.attacks_used

        no_evasion, avoided = branch(False), branch(True)
        self.evidence(two_real_windows=True, settled_both=no_evasion, evaded_second=avoided)
        self.assertEqual(no_evasion, (13, 0.5, 1))
        self.assertEqual(avoided, (14, 0, 1))
