"""R211 actual Protection recipient, enemy-turn limit and shield expiry."""

from hero_audit_lucun_wall_choices import LucunChoices, core, create_hero


class LucunProtectionEdges(LucunChoices):
    def protection_board(self):
        owner, first, second, ally = (create_hero(code, side) for code, side in
                                       (('excel_r211', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.board([(owner, 5, 5), (first, 9, 5), (second, 5, 9), (ally, 7, 5)],
                           (first, second, owner, ally))
        owner.current_hp, owner.current_mana = 0.25, 3
        ally.current_hp, ally.current_mana = 0.25, 0
        first.base_attack_actions_per_turn = 3
        for attacker in (first, second):
            attacker.current_mana, attacker.base_stats.attack = 0, 8
        return board, owner, first, second, ally

    @staticmethod
    def offered(board, actor):
        return {item['action_code'] for item in board.reaction_snapshot_for(actor)['actions']}

    def protection_stops_two_hits_but_needs_a_different_enemy_turn_to_buy_again(self):
        board, owner, first, second, _ = self.protection_board()
        incoming = self.strike(first, owner)
        reply = dict(type='chain_react', unit_id=owner.unit_id, action_code='protection',
                     target_unit_ids=[owner.unit_id])
        board.perform_action(incoming)
        opening = board.pending_chain
        self.assertEqual(opening.queued_action.speed, 1)
        self.assertIn(('protection', 2), {(option.action_code, option.chain_speed)
                                          for option in opening.options_by_unit[owner.unit_id]})
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertIn('protection', self.offered(board, owner))
        self.save_board(board, owner, '三次同敌方轮远射与另一敌方轮对照，保护只护自己，两盾打完不能同敌轮重买。')

        def two_hits(world):
            source, shooter = [world.get_unit(unit.unit_id) for unit in (owner, first)]
            self.play(world, reply)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 2, 1))
            self.play(world, incoming)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                              source.get_skill('protection').uses_this_turn, shooter.attacks_used),
                             (0.25, 2, 0, 1, 2))
            return source

        fatal = self.restore()
        doomed = two_hits(fatal)
        self.assertGreaterEqual(doomed.current_mana, doomed.get_skill('protection').mana_cost)
        fatal.perform_action(incoming)
        self.assertEqual(fatal.pending_chain.current_unit_id(), doomed.unit_id)
        third_options = self.offered(fatal, doomed)
        self.assertNotIn('protection', third_options)
        self.assertIn('sky_sacrifice_wall', third_options)
        with self.assertRaises(core.ActionError):
            fatal.perform_action(reply)
        self.assertEqual(doomed.current_mana, 2)
        self.settle(fatal)
        self.assertEqual(fatal.get_unit(first.unit_id).attacks_used, 3)
        self.assertNotIn(owner.unit_id, fatal.units)

        source = two_hits(board)
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), second)
        board.perform_action(self.strike(second, source))
        self.assertIn('protection', self.offered(board, source))
        self.play(board, reply)
        self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                          source.get_skill('protection').uses_this_turn), (0.25, 1, 1, 1))
        self.play(board, {'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), source)
        self.assertEqual((source.current_hp, source.total_shields()), (0.25, 0))

        foil, payer, enemy, _, victim = self.protection_board()
        foil.perform_action(self.strike(enemy, victim))
        self.assertEqual(foil.pending_chain.current_unit_id(), payer.unit_id)
        self.assertEqual(foil.pending_chain.queued_action.target_unit_ids, [victim.unit_id])
        self.assertEqual(self.offered(foil, payer), {'sky_sacrifice_wall'})
        invalid = dict(type='chain_react', unit_id=payer.unit_id, action_code='protection',
                       target_unit_ids=[victim.unit_id])
        with self.assertRaises(core.ActionError):
            foil.perform_action(invalid)
        self.assertEqual((payer.current_mana, victim.current_hp), (3, 0.25))
        foil.perform_action(self.wall(payer, victim))
        prompt = foil.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.play(foil, dict(type='damage_choice', unit_id=prompt['unit_id'], target_unit_id='decline'))
        self.assertEqual((payer.current_mana, victim.current_hp), (1.5, 0.25))
        self.evidence(actual_units=30, two_same_enemy_hits_stopped_for_one_mana=True,
                      third_same_enemy_options=sorted(third_options), had_mana_for_protection=True,
                      third_unprotected_died=True, next_enemy_activation_cost=1, leftover_expired=True,
                      ally_only_wall_was_legal_and_saved_ally=True)
