"""R205 formal range, resources, caps and round limits for native mana skills."""

from hero_audit_magic_dragon_fee_and_aura import MagicDragonFeeAndAura
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class MagicDragonManaEdges(MagicDragonFeeAndAura):
    def add_mana_reaches_both_sides_and_caps_without_a_turn_limit(self):
        mage, ally, enemy, off_axis, distant = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('bard', 1), ('excel_r162', 2), ('bard', 1), ('bard', 1)))
        board = self.small_board(
            [(mage, Position(5, 5)), (ally, Position(9, 5)), (enemy, Position(5, 8)),
             (off_axis, Position(7, 6)), (distant, Position(10, 5))],
            (mage, ally, enemy, off_axis, distant),
        )
        add = mage.get_skill('add_mana')
        mage.current_mana = 3
        cap = ally.max_mana()
        ally.current_mana = cap - 0.5
        enemy.current_mana = 1
        for invalid in (off_axis, distant):
            with self.assertRaises(ActionError):
                board.perform_action(self.skill(mage, add.code, target_unit_id=invalid.unit_id))
        self.assertEqual((mage.current_mana, add.uses_this_turn), (3, 0))
        turn = board.turn_number
        source = self.skill(mage, add.code, target_unit_id=ally.unit_id)
        self.play(board, source)
        capped = (mage.current_mana, ally.current_mana, add.uses_this_turn)
        self.assertEqual(capped, (2, cap, 1))
        self.play(board, source)
        already_full = (mage.current_mana, ally.current_mana, add.uses_this_turn)
        self.assertEqual(already_full, (1, cap, 2))
        self.play(board, self.skill(mage, add.code, target_unit_id=enemy.unit_id))
        opposing_gain = (mage.current_mana, enemy.current_mana, add.uses_this_turn)
        self.outcome(ally_cap=cap, at_cap=capped, already_full=already_full,
                     opposing_gain=opposing_gain, same_turn=board.turn_number == turn,
                     refused_off_axis_and_distance=True)
        self.assertEqual(opposing_gain, (0, 2, 3))
        self.assertEqual(board.turn_number, turn)

    def drain_consumes_shield_without_transfer_and_refreshes_next_owner_turn(self):
        mage, foe, ally = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r162', 2), ('bard', 1)))
        board = self.small_board(
            [(mage, Position(5, 5)), (foe, Position(9, 5)), (ally, Position(5, 7))],
            (mage, foe, ally),
        )
        drain = mage.get_skill('drain_mana')
        limit = mage.max_mana()
        mage.current_mana = limit - 0.25
        ally.current_mana = 1
        foe.current_mana, foe.shields = 2, 1
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(mage, drain.code, target_unit_id=ally.unit_id))
        self.assertEqual((mage.current_mana, ally.current_mana, drain.uses_this_turn),
                         (limit-0.25, 1, 0))
        action = self.skill(mage, drain.code, target_unit_id=foe.unit_id)
        before_turn = board.turn_number
        self.play(board, action)
        into_shield = (mage.current_mana, foe.current_mana, foe.total_shields(), drain.uses_this_turn)
        self.assertEqual(into_shield, (limit-0.25, 2, 0, 1))
        with self.assertRaises(ActionError):
            board.perform_action(action)
        self.assertEqual((mage.current_mana, foe.current_mana, drain.uses_this_turn), (limit-0.25, 2, 1))
        self.advance(board, mage)
        self.assertGreater(board.turn_number, before_turn)
        self.assertEqual(drain.uses_this_turn, 0)
        self.play(board, action)
        later = (mage.current_mana, foe.current_mana, foe.total_shields(), drain.uses_this_turn)
        self.outcome(first_turn=before_turn, restored_turn=board.turn_number, cap=limit,
                     shielded=into_shield, next_turn=later, rejected_ally=True,
                     rejected_second_same_turn=True)
        self.assertEqual(later, (limit, 1, 0, 1))

