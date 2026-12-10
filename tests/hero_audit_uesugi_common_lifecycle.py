"""R215 native Evasion and Fly Leap landing and cadence boundaries."""

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero


class UesugiCommonLifecycle(LucunChoices):
    def next_turn_declining_native_dash(self, world, actor):
        declined = []
        for _ in range(32):
            world.perform_action(dict(type='end_turn'))
            prompt = world.pending_damage_choice
            if prompt is not None:
                self.assertEqual(prompt['kind'], 'end_dash')
                declined.append(prompt['unit_id'])
                world.perform_action(dict(type='damage_choice', unit_id=prompt['unit_id'], target_unit_id='decline'))
            self.settle(world)
            if world.current_turn_unit() is actor:
                return declined
        self.fail('目标角色未进入下一行动轮。')

    def paid_evasion_denies_invalid_landings_and_third_hit_then_reopens_for_next_enemy(self):
        owner, first, second, ally = (create_hero(code, side) for code, side in (
            ('excel_r215', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        world = self.board([(owner, 2, 0), (first, 6, 0), (second, 0, 4), (ally, 3, 1)],
                           (first, second, owner, ally))
        owner.current_hp = owner.max_health = 4
        owner.current_mana = 2
        first.base_stats.attack, first.base_stats.attack_range = 4, 6
        second.base_stats.attack, second.base_stats.attack_range = 4, 4
        first.base_attack_actions_per_turn = 3
        first.current_mana = second.current_mana = 0
        world.blocked_cells.add((3, 0))
        evasion = owner.get_skill('evasion')

        def react(x, y):
            return dict(type='chain_react', unit_id=owner.unit_id, action_code='evasion', x=x, y=y)

        def attack(attacker):
            world.perform_action(self.strike(attacker, owner))
            return {entry['action_code']: entry for entry in world.reaction_snapshot_for(owner)['actions']}

        first_options = attack(first)
        self.assertEqual(first_options['evasion']['chain_speed'], 2)
        self.save_board(world, owner, '同一敌人三次正式远射。非法回避不扣魔，前两击各花半魔闪开，有魔仍无第三次。同方第二敌人的新回合重获次数。')
        invalid = {'stay': (2, 0), 'blocked': (3, 0), 'occupied': (3, 1), 'off_board': (2, -1), 'too_far': (0, 0)}
        for x, y in invalid.values():
            with self.assertRaises(core.ActionError):
                world.perform_action(react(x, y))
            self.assertEqual((owner.position, owner.current_hp, owner.current_mana, evasion.uses_this_turn),
                             (Position(2, 0), 4, 2, 0))
            self.assertEqual(world.pending_chain.current_unit_id(), owner.unit_id)
        self.play(world, react(1, 0))
        self.assertEqual((owner.position, owner.current_hp, owner.current_mana, evasion.uses_this_turn),
                         (Position(1, 0), 4, 1.5, 1))
        self.assertIn('evasion', attack(first))
        self.play(world, react(0, 0))
        self.assertEqual((owner.position, owner.current_hp, owner.current_mana, evasion.uses_this_turn),
                         (Position(0, 0), 4, 1, 2))

        third = world.build_queued_action(self.strike(first, owner))
        self.assertEqual(third.target_unit_ids, [owner.unit_id])
        self.assertFalse(evasion.can_react_to(world, owner, third)[0])
        self.assertNotIn('evasion', [option.action_code for option in world.available_reaction_options(owner, third)])
        self.assertNotIn('evasion', attack(first))
        with self.assertRaises(core.ActionError):
            world.perform_action(react(0, 1))
        self.settle(world)
        self.assertEqual((owner.position, owner.current_hp, owner.current_mana, evasion.uses_this_turn, first.attacks_used),
                         (Position(0, 0), 3, 1, 2, 3))
        self.assertEqual(self.next_turn_declining_native_dash(world, second), [])
        self.assertIn('evasion', attack(second))
        self.play(world, react(0, 1))
        self.assertEqual((owner.position, owner.current_hp, owner.current_mana, evasion.uses_this_turn, second.attacks_used),
                         (Position(0, 1), 3, 0.5, 1, 1))
        self.evidence(actual_units=30, invalid_landing_refusals=invalid, each_fee=0.5,
                      two_paid_first_turn=True, third_refused_even_with_one_mana=True, real_third_damage=1,
                      second_enemy_resets_quota=True, actual_final_landing=owner.position.to_dict())

    def native_fly_leap_rejects_bad_landings_and_reopens_on_next_owner_turn(self):
        owner, over, occupied, enemy = (create_hero(code, side) for code, side in (
            ('excel_r215', 1), ('bard', 1), ('bard', 1), ('bard', 2)))
        world = self.board([(owner, 5, 5), (over, 7, 5), (occupied, 5, 8), (enemy, 14, 10)],
                           (owner, enemy, over, occupied))
        owner.current_mana = 3
        skill = owner.get_skill('fly_leap')
        self.save_board(world, owner, '飞跃要求恰三格直线和空落点。跨友方正式落地，余魔可用但同轮再次拒绝，放弃原生轮末穿行后在下一本人轮正式恢复。')
        invalid = {'short': (6, 5), 'long': (9, 5), 'bend': (8, 7), 'occupied': (5, 8)}
        for x, y in invalid.values():
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(owner, 'fly_leap', x=x, y=y))
            self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (Position(5, 5), 3, 0))
        crossed_before = over.position, over.current_hp
        start_turn = world.turn_number
        self.play(world, self.skill(owner, 'fly_leap', x=8, y=5))
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn, owner.normal_move_actions_used),
                         (Position(8, 5), 2, 1, 0))
        self.assertEqual((over.position, over.current_hp), crossed_before)
        with self.assertRaises(core.ActionError):
            world.perform_action(self.skill(owner, 'fly_leap', x=11, y=5))
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (Position(8, 5), 2, 1))
        self.assertEqual(self.next_turn_declining_native_dash(world, enemy), [owner.unit_id])
        self.assertEqual(self.next_turn_declining_native_dash(world, owner), [])
        self.assertGreater(world.turn_number, start_turn)
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn), (Position(8, 5), 2, 0))
        self.play(world, self.skill(owner, 'fly_leap', x=11, y=5))
        self.assertEqual((owner.position, owner.current_mana, skill.uses_this_turn, owner.normal_move_actions_used),
                         (Position(11, 5), 1, 1, 0))
        self.evidence(actual_units=30, actual_invalid_landings=invalid, cost_each=1, crossed_ally_untouched=True,
                      second_same_turn_refused=True, real_end_dash_declined=True, renewed_on_next_owner_turn=True,
                      final_landing=owner.position.to_dict())
