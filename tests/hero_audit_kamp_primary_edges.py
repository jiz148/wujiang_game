"""R207's latest mana answer, original blast recipients, and source trait suppression."""

from hero_audit_boxer_ring_contracts import BoxerRingContracts
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero


class KampPrimaryEdges(BoxerRingContracts):
    def saved_answer_drains_two_mana_from_each_real_hit_up_to_available_mana(self):
        kamp, first, next_foe = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(kamp, Position(2, 5)), (first, Position(6, 5)), (next_foe, Position(8, 5))],
                           (kamp, first, next_foe))
        kamp.current_mana, first.current_mana, next_foe.current_mana = 1, 4, 0.5
        for unit in (first, next_foe):
            unit.current_hp = unit.max_health = 10
        action = self.skill(kamp, 'kamp_chain_lightning', target_unit_ids=[first.unit_id, next_foe.unit_id])
        self.assertEqual(board.build_queued_action(action).target_unit_ids, [first.unit_id])
        self.play(board, action)
        actual = dict(source_mana=kamp.current_mana, initial_target_mana=first.current_mana,
                      successor_mana=next_foe.current_mana, target_hp=[first.current_hp, next_foe.current_hp],
                      uses=kamp.get_skill('kamp_chain_lightning').uses_this_turn)
        self.outcome(**actual)
        self.assertEqual(actual, dict(source_mana=2.5, initial_target_mana=2, successor_mana=0,
                                      target_hp=[5, 5], uses=1))

    def blast_retains_the_original_receivers_still_inside_the_declared_rectangle(self):
        kamp, reaction_owner, stays, leaves, arrives = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('excel_r231', 2), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.arena([(kamp, Position(2, 5)), (reaction_owner, Position(5, 5)),
                            (stays, Position(7, 6)), (leaves, Position(7, 4)), (arrives, Position(8, 4))],
                           (kamp, reaction_owner, stays, leaves, arrives))
        kamp.current_mana = 2
        for foe in (reaction_owner, stays, leaves, arrives):
            foe.current_hp = foe.max_health = 10
            foe.base_stats.defense, foe.current_mana = 3, 0
        reaction_owner.current_mana = 1
        cells = [dict(x=x, y=y) for x in range(5, 8) for y in range(4, 7)]
        board.perform_action(self.skill(kamp, 'kamp_lightning_blast', cells=cells))
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual(window.current_unit_id(), reaction_owner.unit_id)
        self.assertIn('knockback', {option.action_code for option in window.options_by_unit[reaction_owner.unit_id]})
        self.assertCountEqual(window.queued_action.target_unit_ids, [reaction_owner.unit_id, stays.unit_id, leaves.unit_id])
        for unit, position in ((leaves, Position(8, 3)), (arrives, Position(7, 4))):
            self.assertFalse(board.move_unit(unit, position, via_skill=True, forced=True, max_distance=1).cancelled)
        self.assertIs(board.pending_chain, window)
        self.play(board, dict(type='chain_react', unit_id=reaction_owner.unit_id, action_code='knockback'))
        actual = dict(original_staying=stays.current_hp, original_leaving=leaves.current_hp,
                      new_occupant=arrives.current_hp, paid=2-kamp.current_mana, reactor_paid=1-reaction_owner.current_mana)
        self.outcome(**actual)
        self.assertEqual(actual, dict(original_staying=9, original_leaving=10, new_occupant=10,
                                      paid=2, reactor_paid=1))

    def true_trait_seal_stops_chain_aftershock_but_does_not_remove_existing_thunder(self):
        kamp, red, defender, nearby = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('excel_r231', 2), ('excel_r206', 2), ('bard', 1)))
        board = self.arena([(kamp, Position(5, 5)), (red, Position(8, 5)),
                            (defender, Position(5, 8)), (nearby, Position(6, 7))],
                           (kamp, red, defender, nearby))
        for unit in (kamp, defender, nearby):
            unit.current_hp = unit.max_health = 12
        nearby.current_mana = red.current_mana = 0
        defender.current_mana = 2
        thunder = self.skill(kamp, 'kamp_thunder_seal', target_unit_id=defender.unit_id)
        self.play(board, thunder)
        self.assertTrue(defender.has_status('电闪雷鸣封锁'))
        self.advance(board, red)
        self.play(board, self.skill(red, 'crimson_red_finger', cells=[dict(x=x, y=5) for x in (7, 6, 5)]))
        self.advance(board, kamp)
        self.assertTrue(kamp.innate_traits_suppressed())
        self.assertTrue(defender.has_status('电闪雷鸣封锁'))
        vital = nearby.current_hp
        attack = self.strike(kamp, defender)
        board.perform_action(attack)
        window = board.pending_chain
        options = ([option.action_code for option in window.options_by_unit.get(defender.unit_id, [])]
                   if window is not None else [])
        self.settle(board)
        kamp.current_mana = 1
        remaining_hp = defender.current_hp
        self.play(board, self.skill(kamp, 'kamp_chain_lightning', target_unit_ids=[defender.unit_id]))
        actual = dict(sealed_defender_reactions=options, chain_damage=remaining_hp-defender.current_hp,
                      bystander_loss=vital-nearby.current_hp, active_thunder_status=defender.has_status('电闪雷鸣封锁'))
        self.outcome(**actual)
        self.assertEqual(actual, dict(sealed_defender_reactions=[], chain_damage=6, bystander_loss=0,
                                      active_thunder_status=True))
