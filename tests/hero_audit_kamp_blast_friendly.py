"""R207 complete standard Blast avoids the harmful version of equal triple kills."""

from hero_audit_kamp_choices import KampChoices, create_hero


class KampBlastFriendly(KampChoices):
    def standard_blast_avoids_extra_friendly_damage_for_equal_three_enemy_kills(self):
        owner, friend = create_hero('excel_r207', 1), create_hero('bard', 1)
        foes = [create_hero('bard', 2) for _ in range(4)]
        pieces = [(owner, 5, 5), (friend, 8, 4), (foes[0], 9, 4), (foes[1], 9, 6),
                  (foes[2], 10, 4), (foes[3], 14, 8)]
        board = self.board(pieces, (owner, *foes, friend))
        owner.current_mana, owner.cannot_move = 2, True
        friend.current_hp, friend.max_health, friend.current_mana, friend.base_stats.defense = 0.5, 4, 0, 4
        for foe in foes[:3]:
            foe.current_hp, foe.current_mana, foe.base_stats.defense = 0.5, 0, 4
        foes[3].current_mana = 0
        code = 'kamp_lightning_blast'
        hand = self.skill(owner, code, cells=[dict(x=x, y=y) for x in (9, 10, 11) for y in (4, 5, 6)])
        unsafe = self.skill(owner, code, cells=[dict(x=x, y=y) for x in (8, 9, 10) for y in (4, 5, 6)])
        targets = [foe.unit_id for foe in foes[:3]]
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, targets)
        self.assertCountEqual(board.build_queued_action(unsafe).target_unit_ids, [*targets, friend.unit_id])
        self.save_board(board, owner, '两处合法3×3都实杀三名敌；其中一处会额外爆破0.5血友军。余波本身只失0.25。')

        wrong = self.restore()
        self.play(wrong, unsafe)
        self.assertNotIn(friend.unit_id, wrong.units)
        self.assertTrue(all(target not in wrong.units for target in targets))

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, targets)
            self.play(world, action)
            self.assertTrue(all(target not in world.units for target in targets))
            self.assertEqual((source.current_mana, world.get_unit(friend.unit_id).current_hp), (0, 0.25))
            return dict(three_kills=True, ally_remaining_hp=0.25, avoided_additional_friendly_blast=True)

        self.compare_active(board, hand, finish, dominated_area=unsafe, ally_destroyed_by_dominated_cast=True)
