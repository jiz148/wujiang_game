"""R214 official boundaries shared by Protection and Fly Leap."""

from hero_audit_yuanosuke_common_choices import YuanosukeCommonChoices, Position, core, create_hero


class YuanosukeCommonEdges(YuanosukeCommonChoices):
    @staticmethod
    def protection(actor, recipient):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='protection',
                    target_unit_ids=[recipient.unit_id])

    def protection_only_covers_self_and_ends_with_the_acting_enemys_turn(self):
        owner, ally, first, second = (
            create_hero(code, side)
            for code, side in (('excel_r214', 1), ('bard', 1), ('bard', 2), ('bard', 2))
        )
        world = self.board([(owner, 5, 5), (ally, 5, 6), (first, 6, 6), (second, 6, 5)],
                           (first, second, owner, ally), total=4)
        owner.current_hp, owner.current_mana = 8, 3
        ally.current_hp, ally.current_mana = 8, 0
        first.current_mana = second.current_mana = 0
        first.base_stats.attack = second.base_stats.attack = 4
        first.base_attack_actions_per_turn = 2
        second.base_attack_actions_per_turn = 3
        protection = owner.get_skill('protection')
        enemy_hits = [0, 0]

        first_ally_hp = ally.current_hp
        world.perform_action(self.strike(first, ally))
        if world.pending_chain:
            self.assertNotIn('protection', [choice.action_code for choice in
                                          world.pending_chain.options_by_unit.get(owner.unit_id, ())])
        self.settle(world)
        self.assertLess(ally.current_hp, first_ally_hp)
        self.assertEqual((owner.current_mana, owner.total_shields(), protection.uses_this_turn), (3, 0, 0))

        world.perform_action(self.strike(first, owner))
        self.assertEqual(world.pending_chain.current_unit_id(), owner.unit_id)
        self.assertIn(('protection', 2), [(choice.action_code, choice.chain_speed) for choice in
                                        world.pending_chain.options_by_unit[owner.unit_id]])
        with self.assertRaises(core.ActionError):
            world.perform_action(self.protection(owner, ally))
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), ally.total_shields()),
                         (8, 3, 0, 0))
        self.play(world, self.protection(owner, owner))
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), protection.uses_this_turn),
                         (8, 2, 1, 1))
        enemy_hits[0] = first.attacks_used

        self.advance(world, second)
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields()), (8, 2, 0))
        world.perform_action(self.strike(second, owner))
        self.assertEqual(world.pending_chain.current_unit_id(), owner.unit_id)
        self.play(world, self.protection(owner, owner))
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), protection.uses_this_turn),
                         (8, 1, 1, 1))
        self.play(world, self.strike(second, owner))
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields(), protection.uses_this_turn),
                         (8, 1, 0, 1))
        world.perform_action(self.strike(second, owner))
        if world.pending_chain:
            self.assertNotIn('protection', [choice.action_code for choice in
                                          world.pending_chain.options_by_unit.get(owner.unit_id, ())])
        self.settle(world)
        self.assertLess(owner.current_hp, 8)
        self.assertEqual((owner.current_mana, owner.total_shields(), protection.uses_this_turn), (1, 0, 1))
        enemy_hits[1] = second.attacks_used
        self.evidence(ally_only_loss=first_ally_hp-ally.current_hp, explicit_ally_rejected=True,
                      real_shields_between_enemy_turns=[1, 0], total_enemy_attacks=enemy_hits,
                      paid_once_per_two_enemies=[1, 1], third_hit_spent_no_fee_and_hurt=8-owner.current_hp)

    def fly_leap_requires_three_in_line_and_an_open_landing_with_one_use_per_own_turn(self):
        owner, over, blocked, enemy = (
            create_hero(code, side) for code, side in (('excel_r214', 1), ('bard', 1), ('bard', 1), ('bard', 2))
        )
        world = self.board([(owner, 5, 5), (over, 7, 5), (blocked, 5, 8), (enemy, 14, 10)],
                           (owner, enemy, over, blocked), total=4)
        owner.current_mana = 3
        skill = owner.get_skill('fly_leap')
        rejected = {"short": (6, 5), "long": (9, 5), "bend": (8, 7), "occupied": (5, 8)}
        states = []
        for case, (x, y) in rejected.items():
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(owner, 'fly_leap', x=x, y=y))
            self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn),
                             (Position(5, 5), 3, 0))
            states.append(dict(case=case, denied_cell={'x': x, 'y': y}))
        ally_before = over.position, over.current_hp
        first_turn = world.turn_number
        self.play(world, self.skill(owner, 'fly_leap', x=8, y=5))
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn, owner.normal_move_actions_used),
                         (Position(8, 5), 2, 1, 0))
        self.assertEqual((over.position, over.current_hp), ally_before)
        with self.assertRaises(core.ActionError):
            world.perform_action(self.skill(owner, 'fly_leap', x=11, y=5))
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (Position(8, 5), 2, 1))
        self.advance(world, enemy)
        self.advance(world, owner)
        self.assertGreater(world.turn_number, first_turn)
        self.assertEqual(skill.uses_this_turn, 0)
        mana_before_second = owner.current_mana
        self.play(world, self.skill(owner, 'fly_leap', x=11, y=5))
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn, owner.normal_move_actions_used),
                         (Position(11, 5), mana_before_second - 1, 1, 0))
        self.evidence(validation_rejections=states, first_turn=first_turn, second_turn=world.turn_number,
                      actual_first_landing={'x': 8, 'y': 5}, actual_second_landing=owner.position.to_dict(),
                      paid_each=1, actual_crossed_ally_untouched=True, same_turn_second_denied=True)
