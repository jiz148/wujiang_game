"""R214's regular paid Evasion limit without any blade credits."""

from hero_audit_yuanosuke_common_choices import YuanosukeCommonChoices, Position, create_hero


class YuanosukeEvasionQuota(YuanosukeCommonChoices):
    def two_paid_evasions_reopen_for_a_new_enemy_without_blade_credits(self):
        actor, first, second, ally = (create_hero(code, side) for code, side in (
            ('excel_r214', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        world = self.board([(actor, 2, 0), (first, 6, 0), (second, 0, 4), (ally, 3, 1)],
                           (first, second, actor, ally), total=4)
        actor.current_hp, actor.current_mana = 4, 2
        first.base_stats.attack, first.base_stats.attack_range = 4, 6
        second.base_stats.attack, second.base_stats.attack_range = 4, 4
        first.base_attack_actions_per_turn = 3
        first.current_mana = second.current_mana = 0
        world.blocked_cells.add((3, 0))
        evasion = actor.get_skill('evasion')

        def first_or_next_attack(attacker):
            world.perform_action(self.strike(attacker, actor))
            return {option['action_code']: option for option in world.reaction_snapshot_for(actor)['actions']}

        def evasion_to(x, y):
            return dict(type='chain_react', unit_id=actor.unit_id, action_code='evasion', x=x, y=y)

        paid = []
        for count, x in enumerate((1, 0), start=1):
            offered = first_or_next_attack(first)
            self.assertEqual(offered['evasion']['chain_speed'], 2)
            self.play(world, evasion_to(x, 0))
            current = actor.position.to_dict(), actor.current_hp, actor.current_mana, evasion.uses_this_turn
            self.assertEqual(current, (dict(x=x, y=0), 4, 2-0.5*count, count))
            paid.append(current)

        third = first_or_next_attack(first)
        self.assertNotIn('evasion', third)
        self.settle(world)
        before = actor.current_hp
        self.assertLess(before, 4)
        self.assertEqual((actor.position, actor.current_mana, evasion.uses_this_turn), (Position(0, 0), 1, 2))
        self.advance(world, second)
        self.assertIn('evasion', first_or_next_attack(second))
        self.play(world, evasion_to(0, 1))
        final = actor.position.to_dict(), actor.current_hp, actor.current_mana, evasion.uses_this_turn
        self.assertEqual(final, (dict(x=0, y=1), before, 0.5, 1))
        self.evidence(paid_per_enemy_turn=paid, third_not_offered=True, hp_after_third=before,
                      hp_loss_after_available_uses=4-before, new_enemy_new_quota=final)
