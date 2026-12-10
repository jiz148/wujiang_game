"""R211 actual festival radius and defenses against both kinds of wheel damage."""

from hero_audit_golden_wheel_native import GoldenWheelNative, create_hero


class LucunEffectBoundaries(GoldenWheelNative):
    def shield_and_native_magic_immunity_apply_to_real_blast_and_burn(self):
        owner, shielded, immune, naked, other = (create_hero(code, side) for code, side in (
            ('excel_r211', 1), ('excel_r210', 2), ('excel_r088', 2), ('bard', 2), ('bard', 2)))
        board = self.arena([(owner, 3, 3), (shielded, 10, 4), (immune, 9, 4), (naked, 8, 4), (other, 15, 8)],
                           (owner, other, shielded, immune, naked))
        wheel = self.summon(board, owner)
        self.advance(board, other)
        self.advance(board, owner)
        for target in (shielded, immune, naked):
            target.current_hp = target.max_health = 10
            target.base_stats.defense, target.current_mana = 5, 0
        self.assertTrue(immune.magic_immunity)
        shielded.shields = 1
        cells = [dict(x=x, y=y) for x in range(7, 11) for y in range(4, 8)]
        self.play(board, self.skill(wheel, 'sun_wheel_blast', cells=cells))
        first = (shielded.current_hp, immune.current_hp, naked.current_hp, shielded.total_shields())
        self.assertEqual(first, (10, 10, 9.5, 0))
        self.advance(board, other)
        shielded.current_mana = 1
        board.perform_action({'type': 'end_turn'})
        self.assertEqual(board.pending_chain.queued_action.payload['effect_code'], 'sun_wheel_burn')
        while board.pending_chain.current_unit_id() != shielded.unit_id:
            board.perform_action({'type': 'chain_skip'})
        self.assertIn('protection', {option.action_code for option in board.pending_chain.options_by_unit[shielded.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=shielded.unit_id, action_code='protection',
                             target_unit_id=shielded.unit_id))
        after = (shielded.current_hp, immune.current_hp, naked.current_hp, shielded.current_mana)
        self.assertEqual(after, (10, 10, 9, 0))
        self.evidence(first_hp_and_remaining_shield=first, burn_hp_and_mana_after_actual_protection=after)

    def festival_checks_owned_wheel_inclusive_radius_and_actual_health_cap(self):
        owner, ally, enemy, outside = (create_hero(code, side) for code, side in (
            ('excel_r211', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.arena([(owner, 3, 3), (ally, 8, 4), (enemy, 8, 7), (outside, 9, 4)],
                           (owner, enemy, outside, ally))
        action = self.skill(owner, 'sun_wheel_festival')
        skill = owner.get_skill('sun_wheel_festival')
        self.assertFalse(skill.can_use(board, owner, action)[0])
        wheel = self.summon(board, owner)
        for target in (owner, wheel, ally, enemy, outside):
            target.current_hp = target.max_health = 4
        ally.current_hp, enemy.current_hp, outside.current_hp = 3.9, 3, 3
        center = wheel.position.offset(1, 1)
        self.assertEqual([center.distance_to(target.position) for target in (ally, enemy, outside)], [3, 3, 4])
        self.assertCountEqual(skill.preview(board, owner)['target_unit_ids'],
                              [owner.unit_id, wheel.unit_id, ally.unit_id, enemy.unit_id])
        mana = owner.current_mana
        self.play(board, action)
        self.assertEqual((wheel.current_hp, ally.current_hp, enemy.current_hp, outside.current_hp), (4, 4, 3.25, 3))
        self.assertEqual(owner.current_mana, mana)
        self.evidence(edge_ally_hp=ally.current_hp, edge_enemy_hp=enemy.current_hp,
                      one_past_edge_hp=outside.current_hp, paid_mana=0, entry_without_owned_wheel_denied=True)
