"""R203 skips a nominally free dice smash that cannot affect any enemy."""

from hero_audit_hammer_dragon_choices import HammerDragonChoices, create_hero


class HammerDragonImmuneFoil(HammerDragonChoices):
    def standard_holds_smash_when_all_adjacent_shields_are_under_real_magic_immunity(self):
        owner = create_hero('excel_r203', 1)
        immune = [create_hero('excel_r' + number, 2) for number in ('088', '117', '183')]
        durable = [create_hero('bard', 2) for _ in range(2)]
        pieces = [(owner, 5, 5), (immune[0], 4, 5), (immune[1], 4, 4), (immune[2], 5, 4),
                  (durable[0], 7, 5), (durable[1], 7, 6)]
        board = self.board(pieces, (owner, *immune, *durable))
        owner.current_mana = 0
        owner.cannot_move = True
        for foe in (*immune, *durable):
            foe.current_mana = 0
            foe.current_hp = foe.max_health = 5
            foe.base_stats.defense = 4
        for foe in immune:
            self.assertTrue(foe.magic_immunity)
            foe.shields = 1

        roar = self.skill(owner, 'hammer_dragon_roar')
        self.play(board, roar)
        self.assertTrue(owner.has_status('锤星龙吼'))
        self.assertFalse(owner.get_skill('hammer_dragon_roar').can_use(board, owner, roar)[0])
        ordinary = self.square(owner, 6, 5)
        for _ in range(2):
            self.play(board, ordinary)
        self.assertEqual((owner.attacks_used, [foe.current_hp for foe in durable]), (2, [4, 4]))
        self.assertFalse(board.basic_attack_resource_allowed(owner, ordinary)[0])

        hand = self.skill(owner, 'drsmash')
        smash = owner.get_skill('drsmash')
        self.assertEqual(smash.mana_cost_for_payload(board, owner, hand), 0)
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [foe.unit_id for foe in immune])
        self.save_board(board, owner, '双普攻已正式用完，龙吼已经施放。三名实际魔免敌军都带盾且相邻。')

        earlier_log_count = len(board.logs)
        self.play(board, hand)
        self.assertEqual(smash.uses_this_turn, 1)
        self.assertTrue(any('DRSMASH掷出' in line for line in board.logs[earlier_log_count:]))
        actual_immune = [(foe.current_hp, foe.total_shields()) for foe in immune]
        self.assertEqual(actual_immune, [(5, 1)] * 3)
        self.assertEqual([foe.current_hp for foe in durable], [4, 4])

        trial = self.restore()
        controlled = trial.get_unit(owner.unit_id)
        score = controlled.get_skill('drsmash').ai_payload_value(trial, controlled, hand)
        chosen = self.choose(trial)
        self.evidence(manual=hand, result_unchanged=actual_immune, smash_score=score, standard=chosen)
        self.assertEqual(chosen.get('type'), 'end_turn')
        self.play(trial, chosen)
        self.assertEqual(controlled.get_skill('drsmash').last_periodic_free_turn,
                         smash.last_periodic_free_turn)
        self.assertFalse(any('DRSMASH掷出' in line for line in trial.logs[earlier_log_count:]))
        self.evidence(manual=hand, result_unchanged=actual_immune, smash_score=score,
                      standard=chosen, held_without_a_die_roll=True)
