"""Kamp's common pull and evasion, on exact-30 boards with full standard AI."""

from hero_audit_kamp_choices import KampChoices, Position, ai, create_hero


class KampPullEvasionChoices(KampChoices):
    def standard_pulls_a_target_into_reach_for_a_real_finishing_attack(self):
        kamp, enemy, reserve = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(kamp, 5, 5), (enemy, 10, 5), (reserve, 14, 8)], (kamp, enemy, reserve))
        kamp.current_mana, kamp.cannot_move = 0.5, True
        enemy.current_hp, enemy.max_health, enemy.current_mana = 1.5, 8, 0
        enemy.base_stats.defense = 3
        hand = self.skill(kamp, 'chain_pull', cells=[dict(x=x, y=5) for x in range(6, 11)])
        self.assertFalse(board.unit_target_in_range_and_line(kamp, enemy, kamp.targeting_range()))
        self.save_board(board, kamp, '范外5格残血敌可被锁链拉到一格，随后可用一次正式普攻击破。')

        def settle(world, command):
            source, foe = world.get_unit(kamp.unit_id), world.get_unit(enemy.unit_id)
            self.assertEqual(command.get('skill_code'), 'chain_pull')
            self.play(world, command)
            self.assertEqual((foe.position, foe.current_hp, source.current_mana), (Position(6, 5), 1, 0))
            action = self.strike(source, foe)
            self.play(world, action)
            self.assertNotIn(foe.unit_id, world.units)
            return dict(target=foe.unit_id, pulled_to=dict(x=6, y=5), mana_remaining=0, killed=True)

        self.compare_active(board, hand, settle)

    def standard_evades_a_verified_lethal_original_cell_attack(self):
        kamp, attacker = create_hero('excel_r207', 1), create_hero('bard', 2)
        board = self.board([(kamp, 5, 5), (attacker, 9, 5)], (attacker, kamp))
        kamp.current_hp, kamp.current_mana = 0.25, 0.5
        attacker.base_stats.attack, attacker.base_stats.attack_range = 10, 4
        board.perform_action(self.strike(attacker, kamp))
        self.assertEqual(board.pending_chain.current_unit_id(), kamp.unit_id)
        self.save_board(board, kamp, '真普攻即将击破坎普，只有半魔可用于回避。')
        lost = self.restore()
        self.settle(lost)
        self.assertNotIn(kamp.unit_id, lost.units)
        control = dict(type='chain_react', unit_id=kamp.unit_id, action_code='evasion', x=5, y=4)

        def settle(world, command):
            source = world.get_unit(kamp.unit_id)
            self.assertEqual(command.get('action_code'), 'evasion')
            self.play(world, command)
            self.assertEqual(source.position.distance_to(Position(5, 5)), 1)
            self.assertEqual((source.current_hp, source.current_mana), (0.25, 0))
            return dict(saved=True, mana_remaining=0)

        manual = settle(board, control)
        standard = self.restore()
        reactor = standard.get_unit(kamp.unit_id)
        options = standard.reaction_snapshot_for(reactor)['actions']
        choice = ai.choose_chain_reaction(standard, reactor, options, 'standard')
        self.evidence(manual=control, manual_result=manual, standard=choice)
        result = settle(standard, choice)
        self.assertEqual(result, manual)
        self.evidence(manual=control, manual_result=manual, standard=choice, standard_result=result,
                      actual_landing=reactor.position.to_dict())
