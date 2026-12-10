"""R206 native trait seal distinct from ordinary skill and action gates."""

from hero_audit_boxer_ring_contracts import BoxerRingContracts
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class BoxerTraitSeal(BoxerRingContracts):
    def red_finger_suppresses_native_combined_reaction_lifesteal_and_extra_attack(self):
        boxer, sealer = create_hero('excel_r206', 1), create_hero('excel_r231', 2)
        board = self.arena([(boxer, Position(5, 5)), (sealer, Position(6, 5))], (sealer, boxer))
        boxer.current_hp, boxer.max_health, boxer.current_mana = 6, 10, 3
        sealer.current_hp = sealer.max_health = 10
        sealer.base_stats.attack, sealer.base_stats.defense, sealer.current_mana = 4, 2, 0
        self.assertFalse(boxer.innate_traits_suppressed())
        self.assertEqual(boxer.attack_actions_per_turn(), 2)

        red = self.skill(sealer, 'crimson_red_finger', cells=[dict(x=x, y=5) for x in (5, 4, 3)])
        self.play(board, red)
        self.assertTrue(boxer.has_status('暗红一指封特性'))
        self.assertTrue(boxer.innate_traits_suppressed())
        self.assertFalse(boxer.cannot_use_skills)
        self.assertTrue(boxer.alive)
        incoming = self.strike(sealer, boxer)
        board.perform_action(incoming)
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), boxer.unit_id)
        sealed = {option.action_code for option in pending.options_by_unit[boxer.unit_id]}
        self.assertIn('protection', sealed)
        self.play(board, dict(type='chain_react', unit_id=boxer.unit_id, action_code='protection'))
        self.assertEqual(boxer.current_mana, 2)

        self.advance(board, boxer)
        self.assertTrue(boxer.innate_traits_suppressed())
        self.assertEqual(boxer.attack_actions_per_turn(), 1)
        boxer_before, sealer_before = boxer.current_hp, sealer.current_hp
        self.play(board, self.strike(boxer, sealer))
        self.assertEqual((boxer.current_hp, sealer.current_hp, boxer.attacks_used),
                         (boxer_before, sealer_before-1, 1))
        with self.assertRaises(ActionError):
            board.perform_action(self.strike(boxer, sealer))
        native_attack = self.skill(boxer, 'ring_taunt')
        self.play(board, native_attack)
        self.assertTrue(sealer.has_status('擂台嘲讽'))
        self.assertEqual(boxer.get_skill('ring_taunt').uses_this_turn, 1)

        board.perform_action({'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), sealer)
        self.assertFalse(boxer.innate_traits_suppressed())
        self.assertEqual(boxer.attack_actions_per_turn(), 2)
        restored_chain = board.pending_chain
        self.assertIsNotNone(restored_chain)
        self.assertEqual(restored_chain.current_unit_id(), boxer.unit_id)
        restored = {option.action_code for option in restored_chain.options_by_unit[boxer.unit_id]}
        self.settle(board)
        self.advance(board, boxer)
        self.assertEqual(boxer.attack_actions_per_turn(), 2)
        restored_hp = boxer.current_hp
        sealer_hp = sealer.current_hp
        for _ in range(2):
            self.play(board, self.strike(boxer, sealer))
        actual = dict(sealed_options=sorted(sealed), restored_options=sorted(restored),
                      sealed_strike_damage=1, sealed_strike_heal=0, sealed_attack_limit=1,
                      native_protection_paid=1, native_ring_used=1, after_expiry_attacks=boxer.attacks_used,
                      after_expiry_damage=sealer_hp-sealer.current_hp,
                      after_expiry_lifesteal=boxer.current_hp-restored_hp)
        self.outcome(**actual)
        self.assertTrue({'block', 'counter', 'boxer_block_counter'}.isdisjoint(sealed))
        self.assertTrue({'block', 'counter', 'boxer_block_counter'} <= restored)
        self.assertEqual((actual['after_expiry_attacks'], actual['after_expiry_damage'],
                          actual['after_expiry_lifesteal']), (2, 2, 0.5))

    def opening_attack_requires_a_legal_line_and_target(self):
        outcomes = []
        for blocked_by in ('outside_attack_line', 'cannot_be_targeted'):
            boxer, foe = (create_hero(code, side) for code, side in (('excel_r206', 1), ('bard', 2)))
            board = self.arena([(boxer, Position(5, 5)), (foe, Position(6, 5))], (boxer, foe))
            boxer.current_hp = boxer.max_health = 10
            boxer.current_mana = foe.current_mana = 0
            foe.base_stats.attack_range = 3
            self.play(board, self.skill(boxer, 'ring_taunt'))
            landing = Position(4, 4) if blocked_by == 'outside_attack_line' else Position(3, 5)
            self.play(board, self.step(boxer, landing))
            self.assertLessEqual(board.distance_between_units(foe, boxer), 3)
            if blocked_by == 'cannot_be_targeted':
                boxer.cannot_be_targeted = True
            self.advance(board, foe)
            self.assertFalse(board.attack_target_allowed(foe, boxer)[0])
            self.assertEqual((foe.attacks_used, boxer.current_hp), (0, 10))
            self.assertFalse(foe.get_status('擂台嘲讽').forces_attack_target(board))
            self.play(board, {'type': 'end_turn'})
            self.assertIsNone(foe.get_status('擂台嘲讽'))
            outcomes.append(dict(blocked_by=blocked_by, attacks=foe.attacks_used, boxer_hp=boxer.current_hp))
        self.outcome(outcomes=outcomes)
