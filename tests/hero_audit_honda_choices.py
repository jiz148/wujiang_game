"""R212 same-board full Standard choices for its native action kit."""

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero


class HondaChoices(LucunChoices):
    def drill(self, actor, x, y, *, dx=1, dy=0):
        return self.skill(actor, 'strong_drill',
                          cells=[dict(x=x + step * dx, y=y + step * dy) for step in range(3)])

    def charge(self, actor, dx, dy):
        return self.skill(actor, 'sengoku_charge', direction=dict(dx=dx, dy=dy))

    def standard_drill_beats_ordinary_against_three_physical_immune_targets(self):
        owner = create_hero('excel_r212', 1)
        foes = [create_hero('bard', 2) for _ in range(3)]
        reserve = create_hero('bard', 2)
        pieces = [(owner, 4, 5), (reserve, 14, 9)]
        pieces.extend((enemy, 6 + index, 5) for index, enemy in enumerate(foes))
        board = self.board(pieces, (owner, *foes, reserve))
        owner.cannot_move = True
        self.assertEqual(len(board.unit_cells(owner)), 4)
        self.assertEqual(owner.current_mana, 0)
        for enemy in foes:
            enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.5, 0, 4
            enemy.physical_immunity = True
        hand = self.drill(owner, 6, 5)
        ids = [enemy.unit_id for enemy in foes]
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, ids)
        self.save_board(board, owner, '四格本多贴身三格命中三名半血物免敌，零魔强钻比普通攻击有效。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, foes[0]))
        self.assertEqual([ordinary.get_unit(uid).current_hp for uid in ids], [0.5] * 3)

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', 'strong_drill', source.unit_id))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, ids)
            self.play(world, action)
            self.assertTrue(all(uid not in world.units for uid in ids))
            self.assertEqual((source.current_mana, source.get_skill('strong_drill').uses_this_turn,
                              source.attacks_used, len(world.unit_cells(source))), (0, 1, 0, 4))
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            return dict(actual_kills=3, fee=0, ordinary_attacks_untouched=True, blocked_repeat=True)

        self.compare_active(board, owner, hand, finish, ordinary_landed_on_physical_immunity=True)

    def standard_charge_takes_four_real_steps_and_kills_three_while_avoiding_the_north_ally(self):
        owner, friend, reserve = (create_hero(code, side) for code, side in
                                   (('excel_r212', 1), ('bard', 1), ('bard', 2)))
        east = [create_hero('bard', 2) for _ in range(3)]
        north = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 4, 5), (friend, 3, 3), (reserve, 14, 9),
                            (east[0], 7, 4), (east[1], 8, 4), (east[2], 10, 7),
                            (north[0], 3, 2), (north[1], 3, 1)], (owner, *east, *north, reserve, friend))
        for unit in (friend, *east, *north):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.5, 0, 4
        east[0].current_mana = 1
        good, bad = self.charge(owner, 1, 0), self.charge(owner, 0, -1)
        skill = owner.get_skill('sengoku_charge')
        self.assertEqual(skill.route(board, owner, (1, 0)), [Position(x, 5) for x in range(5, 9)])
        self.assertEqual(skill.route(board, owner, (0, -1)), [Position(4, y) for y in range(4, 0, -1)])
        self.save_board(board, owner, '向东四步分别面对三名半血敌军，并出现真实普通攻击保护链。北向次优路线虽可击敌，也会击杀盟友。')

        control = self.restore()
        self.play(control, bad)
        self.assertNotIn(friend.unit_id, control.units)
        self.assertTrue(all(unit.unit_id not in control.units for unit in north))

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code')), ('skill', 'sengoku_charge'))
            world.perform_action(action)
            opening_protection = False
            if world.pending_chain is not None:
                window = world.pending_chain
                if window.queued_action.target_unit_ids == [east[0].unit_id]:
                    self.assertEqual((source.position, window.queued_action.action_type,
                                      window.queued_action.payload.get('attack_cost')), (Position(5, 5), 'attack', 0))
                    opening_protection = 'protection' in {
                        option.action_code for option in window.options_by_unit[east[0].unit_id]}
            self.settle(world)
            self.assertEqual((source.attacks_used, source.current_mana,
                              source.get_skill('sengoku_charge').uses_this_turn), (0, 0, 1))
            return dict(landing=source.position.to_dict(), east_kills=sum(unit.unit_id not in world.units for unit in east),
                        friend_alive=friend.unit_id in world.units, true_attack_reaction=opening_protection)

        expected = finish(board, good)
        self.assertEqual(expected, dict(landing={'x': 8, 'y': 5}, east_kills=3,
                                        friend_alive=True, true_attack_reaction=True))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=good, manual_result=expected, actual_north_foil=bad,
                      north_kills_ally=True, standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=good, manual_result=expected, actual_north_foil=bad,
                      north_kills_ally=True, standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

    def standard_roar_heals_and_earns_a_second_real_drill_after_both_native_actions(self):
        owner, starter, near, further, reserve = (create_hero(code, side) for code, side in
                                                  (('excel_r212', 1), ('bard', 2), ('bard', 2),
                                                   ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 8), (starter, 6, 8), (near, 6, 4), (further, 7, 4), (reserve, 14, 9)],
                           (owner, starter, near, further, reserve))
        owner.current_hp, owner.max_health = 1, 8
        for foe in (starter, near, further, reserve):
            foe.current_hp = foe.max_health = 8
            foe.current_mana, foe.base_stats.defense = 0, 4
        self.play(board, self.drill(owner, 6, 8))
        self.play(board, self.charge(owner, 0, -1))
        self.assertEqual((owner.position, owner.get_skill('strong_drill').uses_this_turn,
                          owner.get_skill('sengoku_charge').uses_this_turn), (Position(4, 4), 1, 1))
        available_after = self.drill(owner, 6, 4)
        hand = self.skill(owner, 'sengoku_roar')
        self.save_board(board, owner, '本多只剩1/8血，强钻与突进均已正式消耗。咆哮能回满且重开同轮真实可伤的强钻。')

        without = self.restore()
        with self.assertRaises(core.ActionError):
            without.perform_action(available_after)
        self.assertEqual(without.get_unit(owner.unit_id).current_hp, 1)

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code')), ('skill', 'sengoku_roar'))
            self.play(world, action)
            self.assertEqual((source.current_hp, source.get_skill('strong_drill').uses_this_turn,
                              source.get_skill('sengoku_charge').uses_this_turn,
                              source.get_skill('sengoku_roar').cooldown_remaining), (8, 0, 0, 4))
            targets = [world.get_unit(unit.unit_id) for unit in (near, further)]
            hp = [unit.current_hp for unit in targets]
            self.play(world, available_after)
            self.assertEqual([unit.current_hp for unit in targets], [value - 0.5 for value in hp])
            self.assertFalse(source.get_skill('sengoku_roar').can_use(world, source, action)[0])
            return dict(healed_from_1_to_8=True, native_counters_reopened=True,
                        actual_refreshed_drill_damage=[0.5, 0.5], roar_cooldown=4)

        self.compare_active(board, owner, hand, finish, actual_previously_spent_drill_denied=True)

    def standard_release_chooses_original_square_that_reaches_three_real_follow_up_attacks(self):
        owner = create_hero('excel_r212', 1)
        east, southeast, south, reserve = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(owner, 5, 5), (east, 8, 6), (southeast, 8, 8), (south, 6, 8), (reserve, 14, 9)],
                           (owner, east, southeast, south, reserve))
        owner.current_hp = owner.max_health = 8
        for foe in (east, southeast, south):
            foe.current_hp, foe.base_stats.defense, foe.current_mana, foe.magic_immunity = 1, 5, 0, True
        body = set(board.unit_cells(owner))
        ring = {cell for position in body for cell in board.neighbors(position)} - body
        board.blocked_cells.update((cell.x, cell.y) for cell in ring)
        code = 'honda_limit_release'
        ready = owner.get_skill(code)
        wanted, inferior = Position(6, 6), Position(5, 5)
        self.assertCountEqual(ready.options(board, owner), body)
        self.assertFalse(owner.get_skill('sengoku_charge').can_use(board, owner)[0])
        self.assertFalse({enemy.unit_id for enemy in (east, southeast, south)}
                         & set(board.basic_attack_target_ids_for_payload(owner)))
        right, wrong = [self.skill(owner, code, **cell.to_dict()) for cell in (wanted, inferior)]
        self.save_board(board, owner, '四个原占格都可解除。墙封原冲锋，右下原占格唯一能在变形后本轮普攻击中三名魔免敌。')

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code')), ('skill', code))
            self.play(world, action)
            self.assertEqual((len(world.unit_cells(source)), source.has_flying, source.stat('attack'),
                              source.stat('defense'), source.targeting_range(), source.current_mana,
                              source.attack_actions_per_turn(), source.normal_move_actions_per_turn()),
                             (1, False, 6, 4, 2, 5, 3, 2))
            self.assertFalse(source.get_skill('strong_drill').can_use(world, source)[0])
            self.assertTrue({'protection', 'fly_leap', 'large_pierce', 'large_dragon_breath'} <= source.skill_map().keys())
            for enemy in (east, southeast, south):
                if enemy.unit_id in world.basic_attack_target_ids_for_payload(source):
                    self.play(world, self.strike(source, enemy))
            return dict(actual_landing=source.position.to_dict(),
                        actual_kills=sum(enemy.unit_id not in world.units for enemy in (east, southeast, south)),
                        attacks_spent=source.attacks_used, positive_mana=source.current_mana)

        inferior_result = finish(self.restore(), wrong)
        self.assertEqual(inferior_result['actual_kills'], 0)
        expected = finish(board, right)
        self.assertEqual(expected, dict(actual_landing={'x': 6, 'y': 6}, actual_kills=3,
                                        attacks_spent=3, positive_mana=5))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=right, manual_result=expected, other_legal_anchor=wrong,
                      real_other_anchor_result=inferior_result, standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=right, manual_result=expected, other_legal_anchor=wrong,
                      real_other_anchor_result=inferior_result, standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)
