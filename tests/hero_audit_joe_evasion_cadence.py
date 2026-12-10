"""R217 paid Evasion illegal landings, same-turn cap and new-turn reopening."""

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero


class JoeEvasionCadence(LucunChoices):
    def native_evasion_refuses_illegal_landing_and_third_use_then_resets(self):
        joe, first, second, occupied = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        world = self.board([(joe, 2, 0), (first, 6, 0), (second, 0, 4), (occupied, 3, 1)],
                           (first, second, joe, occupied))
        joe.current_hp = joe.max_health = 4
        joe.current_mana = 2
        first.base_stats.attack = second.base_stats.attack = 4
        first.base_stats.attack_range, second.base_stats.attack_range = 6, 4
        first.base_attack_actions_per_turn = 3
        first.current_mana = second.current_mana = 0
        world.blocked_cells.add((3, 0))
        evasion = joe.get_skill('evasion')

        def answer(x, y):
            return dict(type='chain_react', unit_id=joe.unit_id, action_code='evasion', x=x, y=y)

        def attack(attacker):
            world.perform_action(self.strike(attacker, joe))
            return {entry['action_code']: entry for entry in world.reaction_snapshot_for(joe)['actions']}

        self.assertEqual(attack(first)['evasion']['chain_speed'], 2)
        self.save_board(world, joe, 'joe-evasion-edge-two-per-enemy-turn')
        illegal = dict(stay=(2, 0), blocked=(3, 0), occupied=(3, 1), off_board=(2, -1), too_far=(0, 0))
        for destination in illegal.values():
            with self.assertRaises(core.ActionError):
                world.perform_action(answer(*destination))
            self.assertEqual((joe.position, joe.current_hp, joe.current_mana, evasion.uses_this_turn),
                             (Position(2, 0), 4, 2, 0))
            self.assertEqual(world.pending_chain.current_unit_id(), joe.unit_id)
        self.play(world, answer(1, 0))
        self.assertEqual((joe.position, joe.current_hp, joe.current_mana, evasion.uses_this_turn),
                         (Position(1, 0), 4, 1.5, 1))
        self.assertIn('evasion', attack(first))
        self.play(world, answer(0, 0))
        self.assertEqual((joe.position, joe.current_hp, joe.current_mana, evasion.uses_this_turn),
                         (Position(0, 0), 4, 1, 2))

        third = world.build_queued_action(self.strike(first, joe))
        self.assertEqual(third.target_unit_ids, [joe.unit_id])
        self.assertFalse(evasion.can_react_to(world, joe, third)[0])
        self.assertNotIn('evasion', attack(first))
        with self.assertRaises(core.ActionError):
            world.perform_action(answer(0, 1))
        self.settle(world)
        self.assertEqual((joe.position, joe.current_hp, joe.current_mana, evasion.uses_this_turn, first.attacks_used),
                         (Position(0, 0), 3, 1, 2, 3))

        self.advance(world, second)
        self.assertIn('evasion', attack(second))
        self.play(world, answer(0, 1))
        self.assertEqual((joe.position, joe.current_hp, joe.current_mana, evasion.uses_this_turn, second.attacks_used),
                         (Position(0, 1), 3, 0.5, 1, 1))
        self.evidence(actual_units=len(world.all_units()), illegal=illegal, fee_each=0.5,
                      same_enemy_third_refused_with_mana=True, actual_third_damage=1,
                      new_enemy_turn_reopened=True, final_landing=joe.position.to_dict())
