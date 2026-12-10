"""R216 Gale layers and Ice Thorn cooldown across actual personal turns."""

from hero_audit_frost_dragon_choices import FrostDragonChoices, core, create_hero


class FrostDragonLifecycle(FrostDragonChoices):
    @staticmethod
    def gale_state(target):
        durations = sorted(status.duration for status in target.statuses if status.name == '冰霜狂风')
        return durations, target.stat('speed'), target.stat('defense')

    def free_then_paid_gale_and_next_turn_free_layer_expire_on_separate_personal_clocks(self):
        dragon = create_hero('excel_r216', 1)
        observer, target, reserve = [create_hero('bard', 2) for _ in range(3)]
        world = self.frosted_board([(dragon, 5, 5), (observer, 12, 12), (target, 9, 5), (reserve, 14, 12)],
                                   (dragon, observer, target, reserve))
        target.current_hp = target.max_health = 8
        target.current_mana = 0
        target.base_stats.speed = target.base_stats.defense = 5
        gale = dragon.get_skill('frost_gale')
        cast = self.gale_cast(dragon, True)
        self.assertEqual(world.build_queued_action(cast).target_unit_ids, [target.unit_id])
        self.save_board(world, dragon, '30单位。第一次免费、同本人轮续用收费1.5。实际经过受体一轮后再加独立层，分别等三次本人的轮末。')

        started = dragon.current_mana
        first_turn = world.turn_number
        self.assertEqual(gale.mana_cost_for_payload(world, dragon, cast), 0)
        self.play(world, cast)
        self.assertEqual((dragon.current_mana, gale.uses_this_turn, self.gale_state(target)), (started, 1, ([3], 4, 4)))
        self.assertEqual(gale.mana_cost_for_payload(world, dragon, cast), 1.5)
        self.play(world, cast)
        self.assertEqual((dragon.current_mana, gale.uses_this_turn, self.gale_state(target)), (started - 1.5, 2, ([3, 3], 3, 3)))
        self.assertEqual(target.current_hp, 8)

        self.advance(world, observer)
        self.assertEqual(self.gale_state(target), ([3, 3], 3, 3))
        self.advance(world, target)
        self.assertEqual(self.gale_state(target), ([3, 3], 3, 3))
        self.advance(world, reserve)
        first_target_end = self.gale_state(target)
        self.assertEqual(first_target_end, ([2, 2], 3, 3))

        self.advance(world, dragon)
        self.assertGreater(world.turn_number, first_turn)
        self.assertEqual((gale.uses_this_turn, gale.mana_cost_for_payload(world, dragon, cast)), (0, 0))
        self.play(world, cast)
        staggered = self.gale_state(target)
        self.assertEqual((dragon.current_mana, gale.uses_this_turn, staggered), (started - 1.5, 1, ([2, 2, 3], 2, 2)))
        self.assertEqual(target.current_hp, 8)

        target_ends = [first_target_end]
        for expected in (([1, 1, 2], 2, 2), ([1], 4, 4), ([], 5, 5)):
            self.advance(world, target)
            self.advance(world, reserve)
            state = self.gale_state(target)
            self.assertEqual(state, expected)
            target_ends.append(state)
        self.evidence(unit_count=30, real_fees_for_first_paid_and_staggered=[0, 1.5, 0], same_turn_can_stack=True,
                      other_units_and_target_turn_start_leave_duration_unchanged=True,
                      target_personal_end_ticks=target_ends, staggered_actual_state=staggered,
                      damage_dealt_by_gale=0, genuine_gale_counter_reset=True)

    def native_ice_thorn_refuses_until_three_caster_turn_ends_and_then_recasts(self):
        dragon = create_hero('excel_r216', 1)
        target, observer = [create_hero('bard', 2) for _ in range(2)]
        world = self.frosted_board([(dragon, 5, 5), (target, 12, 5), (observer, 15, 12)],
                                   (dragon, target, observer))
        target.current_hp = target.max_health = 8
        target.current_mana = 3
        target.base_stats.defense = 4
        thorn = dragon.get_skill('ice_thorn')
        cast = self.skill(dragon, 'ice_thorn', cells=[dict(x=x, y=5) for x in range(7, 13)])
        self.assertEqual(world.build_queued_action(cast).target_unit_ids, [target.unit_id])
        self.save_board(world, dragon, '寒冰刺到第六格的真实敌人。同轮拒绝，敌方结束轮次不减冷却，第三个本方轮末后再次正式清魔。')
        own_mana = dragon.current_mana
        self.play(world, cast)
        self.assertEqual((thorn.cooldown_remaining, dragon.current_mana, target.current_mana), (3, own_mana, 0))
        cooldown_seen, blocked_mana = [3], []

        def deny_in_own_turn():
            before = target.current_hp, target.current_mana
            with self.assertRaises(core.ActionError):
                world.perform_action(cast)
            self.assertEqual((target.current_hp, target.current_mana), before)
            self.assertEqual(dragon.current_mana, own_mana)
            blocked_mana.append(target.current_mana)

        deny_in_own_turn()
        for expected in (2, 1, 0):
            self.advance(world, target)
            self.assertEqual(thorn.cooldown_remaining, expected)
            self.advance(world, observer)
            self.assertEqual(thorn.cooldown_remaining, expected)
            self.advance(world, dragon)
            self.assertEqual(thorn.cooldown_remaining, expected)
            cooldown_seen.append(expected)
            if expected:
                deny_in_own_turn()

        self.assertTrue(thorn.can_use(world, dragon, cast)[0])
        restored = target.current_mana
        self.assertGreater(restored, 0)
        self.play(world, cast)
        self.assertEqual((thorn.cooldown_remaining, dragon.current_mana, target.current_mana), (3, own_mana, 0))
        self.evidence(actual_units=30, actual_cooldown_sequence=cooldown_seen,
                      same_and_next_two_owner_turn_attempts_refused=len(blocked_mana),
                      opposing_turns_do_not_tick=True, actual_restored_target_mana=restored,
                      real_repeated_drain=True, cooldown_after_repeat=thorn.cooldown_remaining)
