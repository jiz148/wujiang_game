"""R177 compulsory declarations when both room seats are human."""

from pathlib import Path

from hero_audit_ziyan_duel import ZiyanDuelAudit
from wujiang.tactical.rooms.multiplayer import GameRoom
from wujiang.tools.ai_stress import atomic_json


class ZiyanRoomTimeoutAudit(ZiyanDuelAudit):
    def two_human_deadlines_declare_a_required_arc_then_end_the_turn(self):
        board, actor, opponent, _ = self.current_duel_board('elite_soldier')
        actor.stat_minimums = {**actor.stat_minimums, 'attack': 0}
        actor.base_stats.attack = 0
        opponent.current_mana = 0
        self.start_duel(board, actor, opponent)
        self.settle(board)
        self.assertEqual(actor.get_status(self.status).opponent_id, opponent.unit_id)
        self.assertEqual(opponent.get_status(self.status).opponent_id, actor.unit_id)
        self.assertEqual((actor.stat('attack'), actor.attacks_used), (0, 0))

        room = GameRoom('R177TIME', mode='classic', seat_count=2)
        room.battle, room.status = board, 'battle'
        room.fast_ai_simulation = True
        room.turn_timeout_seconds = 10
        for seat, unit in ((1, actor), (2, opponent)):
            room.seats[seat].controller_type = 'human'
            unit.owner_seat_id = seat

        before = actor.current_hp, opponent.current_hp, board.turn_number, board.completed_turns
        room._sync_turn_timer(now=100)
        self.assertEqual(room.turn_deadline_at, 110)
        self.assertFalse(room._process_due_turn_timeout(now=109))
        self.assertTrue(room._process_due_turn_timeout(now=110))
        timeout_attack = dict(room.last_action_meta)
        self.assertEqual((timeout_attack['reason'], timeout_attack['action_type'], timeout_attack['actor_id'],
                          timeout_attack['target_unit_ids'], timeout_attack['actor_is_ai']),
                         ('turn_timeout', 'attack', actor.unit_id, [opponent.unit_id], False))
        self.assertEqual(room.last_turn_timeout['action'], 'attack')
        self.assertIsNone(board.pending_chain)
        self.assertIs(board.current_turn_unit(), actor)
        self.assertEqual((actor.current_hp, opponent.current_hp, board.turn_number, board.completed_turns), before)
        self.assertEqual((actor.attacks_used, actor.get_status(self.status).attack_declared_turn), (1, before[2]))
        self.assertEqual((room.last_action_id, room.turn_deadline_at), (1, 120))

        self.assertFalse(room._process_due_turn_timeout(now=119))
        self.assertTrue(room._process_due_turn_timeout(now=120))
        self.assertEqual((room.last_turn_timeout['seat_id'], room.last_turn_timeout['action']), (1, 'end_turn'))
        self.assertEqual((room.last_action_id, room.last_action_meta['action_type'], room.turn_deadline_at),
                         (2, 'end_turn', 130))
        self.assertIs(board.current_turn_unit(), opponent)
        self.assertEqual((actor.attacks_used, opponent.attacks_used, board.completed_turns),
                         (1, 0, before[3] + 1))
        atomic_json(Path('outcome.json'), dict(attack_timeout=timeout_attack, end_timeout=room.last_turn_timeout,
                    next_actor=opponent.unit_id, prior_turn=before[2], unchanged_hp=list(before[:2])))
