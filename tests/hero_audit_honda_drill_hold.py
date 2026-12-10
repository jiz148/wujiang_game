"""R212 refuses a higher-rated Strong Drill line with two magic-immune recipients."""

from hero_audit_honda_choices import HondaChoices, create_hero


class HondaDrillHold(HondaChoices):
    def standard_drill_prefers_a_lethal_line_over_magic_immune_foil(self):
        owner = create_hero('excel_r212', 1)
        immune = [create_hero('bard', 2) for _ in range(2)]
        vulnerable = [create_hero('bard', 2) for _ in range(2)]
        reserve = create_hero('bard', 2)
        board = self.board([(owner, 4, 5), (immune[0], 6, 5), (immune[1], 7, 5),
                            (vulnerable[0], 4, 7), (vulnerable[1], 4, 8), (reserve, 14, 9)],
                           (owner, *immune, *vulnerable, reserve))
        owner.cannot_move = True
        owner.current_hp = owner.max_health = 8
        for enemy in immune:
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 1, 0, 3
            enemy.magic_immunity = True
        for enemy in vulnerable:
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.5, 0, 4
        for enemy in (*immune, *vulnerable):
            enemy.physical_immunity = True
        hand = self.drill(owner, 4, 7, dx=0, dy=1)
        waste = self.drill(owner, 6, 5)
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [unit.unit_id for unit in vulnerable])
        self.assertCountEqual(board.build_queued_action(waste).target_unit_ids, [unit.unit_id for unit in immune])
        self.save_board(board, owner, '两条强钻均合法且各命中两敌。东面防御较低但都魔免，南面两敌可被真实强钻击杀。')

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code')), ('skill', 'strong_drill'))
            self.play(world, action)
            return dict(vulnerable_kills=sum(unit.unit_id not in world.units for unit in vulnerable),
                        immune_hp=[world.get_unit(unit.unit_id).current_hp for unit in immune],
                        used=source.get_skill('strong_drill').uses_this_turn, mana=source.current_mana)

        waste_result = finish(self.restore(), waste)
        self.assertEqual(waste_result, dict(vulnerable_kills=0, immune_hp=[1, 1], used=1, mana=0))
        expected = finish(board, hand)
        self.assertEqual(expected, dict(vulnerable_kills=2, immune_hp=[1, 1], used=1, mana=0))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, legal_waste=waste, real_waste_result=waste_result,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, legal_waste=waste, real_waste_result=waste_result,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)
