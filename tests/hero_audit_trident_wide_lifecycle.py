"""R210 fixed wide-attack cells and armed pursuit surviving its source."""

from hero_audit_hot_trident_edges import FlameChargeEntrant, HotTridentEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class WideAttackEntrant(FlameChargeEntrant):
    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.action_type == 'attack' and response.actor_id == self.evader.unit_id
                and response.payload.get('action_code') == 'evasion'):
            battle.move_unit(self.entrant, self.old_cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, max_distance=1)


class TridentWideLifecycle(HotTridentEdges):
    def wide_attack_keeps_old_footprint_hits_new_occupant_and_renews_after_lifesteal_caps(self):
        owner, reactor, evader, entrant, staying = (create_hero(code, team) for code, team in (
            ('excel_r210', 1), ('fire_funeral', 2), ('excel_r168', 2), ('bard', 2), ('bard', 2)))
        start, knocked = Position(5, 5), Position(6, 5)
        board = self.arena([(owner, (5, 5)), (reactor, (4, 5)), (evader, (7, 5)),
                            (entrant, (8, 6)), (staying, (3, 7))],
                           (owner, reactor, evader, entrant, staying))
        owner.current_hp, owner.max_health, owner.current_mana = 3.9, 4, 0
        for piece in (reactor, evader, entrant, staying):
            piece.current_hp = piece.max_health = 10
            piece.base_stats.defense, piece.current_mana = 4, 0
        reactor.current_mana, evader.current_mana = 1, 0.5
        owner.traits.append(WideAttackEntrant(evader, entrant).bind(owner))
        declaration = self.strike(owner, reactor)
        board.perform_action(declaration)
        queued = board.pending_chain.queued_action
        true_cells = {Position(x, y) for x in (3, 4, 5, 6, 7) for y in (3, 4, 5, 6, 7)} - {start}
        self.assertEqual(set(queued.target_cells), true_cells)
        self.assertCountEqual(queued.target_unit_ids, [reactor.unit_id, evader.unit_id, staying.unit_id])
        responses = {
            reactor.unit_id: dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'),
            evader.unit_id: dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=8, y=5),
        }
        for _ in range(12):
            if board.pending_chain is None:
                break
            active = board.pending_chain.current_unit_id()
            board.perform_action(responses.pop(active, {'type': 'chain_skip'}))
        self.assertIsNone(board.pending_chain)
        self.assertFalse(responses)
        self.assertEqual(owner.position, knocked)
        self.assertEqual((staying.position, staying.current_hp), (Position(3, 7), 9.5))
        self.assertEqual((evader.position, evader.current_hp), (Position(8, 5), 10))
        self.assertEqual((entrant.position, entrant.current_hp), (Position(7, 5), 9.5))
        self.assertEqual((reactor.current_hp, reactor.total_shields()), (10, 0))
        self.assertEqual((owner.current_hp, owner.attacks_used), (4, 1))
        self.assertEqual([mark.count for mark in self.marks(evader, owner)], [1])
        self.assertFalse(self.marks(entrant, owner))
        self.assertEqual(set(queued.target_cells), true_cells)
        second = self.strike(owner, entrant)
        self.play(board, second)
        self.assertEqual((owner.current_hp, owner.attacks_used, entrant.current_hp), (4, 2, 9))
        with self.assertRaises(ActionError):
            board.perform_action(second)
        self.advance(board, owner)
        self.assertEqual(owner.attacks_used, 0)
        # A native third attack is legal only once the same owner turn recurs.
        self.play(board, second)
        self.assertEqual(owner.attacks_used, 1)
        self.evidence(original_footprint_cells=len(true_cells), actual_source_shift=owner.position.to_dict(),
                      original_corner_lost_hp=0.5, late_entrant_lost_hp=0.5,
                      evader_left_area_unchanged=True, original_declaration_still_marked_evader=True,
                      gained_only_missing_0_1_hp=True, two_attacks_within_turn_then_reset=True)

    def already_armed_pursuit_still_uses_actual_recipient_turn_end_after_source_destruction(self):
        owner, target, killer, reserve = (create_hero(code, team) for code, team in (
            ('excel_r210', 1), ('excel_r088', 2), ('bard', 2), ('bard', 1)))
        board = self.arena([(owner, (3, 5)), (target, (8, 5)), (killer, (10, 5)), (reserve, (2, 2))],
                           (owner, killer, target, reserve))
        owner.current_hp, owner.max_health, owner.current_mana = 0.25, 4, 1
        target.current_hp, target.max_health, target.current_mana, target.shields = 6, 12, 0, 1
        killer.current_hp, killer.max_health, killer.current_mana = 8, 8, 0
        killer.base_stats.attack, killer.base_stats.defense = 8, 4
        self.play(board, self.charge(owner))
        self.play(board, self.strike(owner, target))
        self.assertEqual((owner.position, target.current_hp, self.marks(target, owner)[0].count),
                         (Position(9, 5), 6, 2))
        self.advance(board, killer)
        self.play(board, self.strike(killer, owner))
        self.assertNotIn(owner.unit_id, board.units)
        self.assertIn(owner, board.destroyed_units)
        self.assertIsNone(board.winner)
        self.assertEqual((target.current_hp, self.marks(target, owner)[0].count), (6, 2))
        self.advance(board, target)
        self.assertEqual(target.current_hp, 6)
        self.play(board, {'type': 'end_turn'})
        self.assertEqual(target.current_hp, 5.75)
        self.assertFalse(self.marks(target, owner))
        self.assertIsNone(board.winner)
        self.evidence(actual_source_destroyed=True, round_continued_with_reserve=True,
                      hp_before_recipient_end=6, hp_after_recipient_end=5.75, mark_consumed=True)
