"""Review controlled-turn previews and the missing-anchor checkpoint fallback."""

from hero_audit_soul_guards import SoulGuards
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class SoulReview(SoulGuards):
    def controlled_targetless_skill_remains_listable(self):
        soul, target, other = (create_hero(code, side) for code, side in
                               (('excel_r078', 1), ('excel_r338', 2), ('elite_soldier', 2)))
        board = self.make_board([(soul, 5, 5), (target, 7, 5), (other, 12, 8)], (soul, target, other))
        board.perform_action(dict(type='skill', unit_id=soul.unit_id, skill_code='soul_control',
                                  target_unit_id=target.unit_id))
        self.settle(board)
        self.assertEqual(target.player_id, 1)
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertIs(board.current_turn_unit(), target)
        skill = target.get_skill('specialization_start')
        available, reason = skill.can_use(board, target)
        self.assertFalse(available)
        self.assertIn('没有己方实验体', reason)
        state = board.action_snapshot_for(target)
        entry = next(action for action in state['actions'] if action.get('code') == skill.code)
        self.assertFalse(entry['available'])

    def missing_saved_anchor_allows_waiting(self):
        soul, target, foe, neighbor = (create_hero(code, side) for code, side in
                                       (('excel_r078', 1), ('excel_r031', 2),
                                        ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(soul, 5, 5), (target, 8, 5), (foe, 4, 5), (neighbor, 9, 5)],
                                (soul, foe, target, neighbor))
        soul.current_hp = 0.25
        foe.base_stats.attack = 10
        board.perform_action(dict(type='skill', unit_id=soul.unit_id, skill_code='soul_control',
                                  target_unit_id=target.unit_id))
        self.settle(board)
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        board.perform_action(dict(type='attack', unit_id=foe.unit_id, target_unit_id=soul.unit_id))
        self.settle(board)
        self.assertFalse(soul.alive)
        self.advance(board, target)
        status = target.get_status('操纵')
        self.assertEqual(status.center(board), core.Position(5, 5))
        self.assertTrue(target.get_skill('shensu').can_use(board, target)[0])
        # Older incomplete checkpoints can lack the last known anchor.
        status.last_center = None
        self.assertIsNone(status.center(board))
        for payload in (
            dict(type='move', unit_id=target.unit_id, x=8, y=6),
            dict(type='attack', unit_id=target.unit_id, target_unit_id=neighbor.unit_id),
            dict(type='skill', unit_id=target.unit_id, skill_code='shensu'),
        ):
            with self.assertRaises(core.ActionError):
                board.perform_action(payload)
        self.assertEqual(target.position, core.Position(8, 5))
        self.assertEqual(status.duration, 3)
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertEqual((target.position, status.duration), (core.Position(8, 5), 2))
