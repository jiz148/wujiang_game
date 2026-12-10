"""R216 full Standard choices on same signed exact-thirty boards."""

import random

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero


class FrostDragonChoices(LucunChoices):
    def frosted_board(self, pieces, order, *, filler='bard'):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=20, height=20)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for index in range(30 - len(board.all_units())):
            board.add_unit(create_hero(filler, 1), Position(1 + index % 17, 17 + index // 17))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.settle(board)
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), 30)
        self.assertEqual(len(board.unit_cells(order[0])), 4)
        return board

    def weather_choice_board(self, *, allies_affected=False):
        owner = create_hero('excel_r216', 1)
        ally = create_hero('bard' if allies_affected else 'excel_r383', 1)
        enemy, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.frosted_board([(owner, 5, 5), (ally, 12, 3), (enemy, 15, 6), (reserve, 14, 12)],
                                   (owner, ally, enemy, reserve) if allies_affected else (owner, enemy, ally, reserve),
                                   filler='bard' if allies_affected else 'excel_r383')
        for unit in (ally, enemy, reserve):
            unit.current_mana = 1
        return board, owner, ally, enemy

    def standard_starts_frost_to_cut_non_ice_skill_affordability_without_taxing_ice(self):
        board, owner, ally, enemy = self.weather_choice_board()
        weather = self.skill(owner, 'frost_weather')
        buff = self.skill(enemy, 'defend_twice', target_unit_id=enemy.unit_id)
        self.assertTrue(owner.get_skill('frost_weather').can_use(board, owner, weather)[0])
        self.assertFalse(board.has_weather('寒霜'))
        enemy_speed, ally_speed = enemy.stat('speed'), ally.stat('speed')
        self.assertEqual(enemy.get_skill('defend_twice').mana_cost_for_payload(board, enemy, buff), 1)
        self.save_board(board, owner, '实际冰队成员占优且敌方离开本轮前向控制范围。寒霜立即改变非冰敌军下一轮的正式付魔条件。')

        clear = self.restore()
        opponent = clear.get_unit(enemy.unit_id)
        self.advance(clear, opponent)
        before_guard = opponent.stat('defense')
        self.play(clear, buff)
        self.assertEqual((opponent.current_mana, opponent.stat('defense')), (0, before_guard + 1))

        def finish(world, action):
            source, ice, opponent = [world.get_unit(unit.unit_id) for unit in (owner, ally, enemy)]
            self.assertEqual(action.get('skill_code'), 'frost_weather')
            self.play(world, action)
            self.assertTrue(world.has_weather('寒霜'))
            self.assertEqual((source.stat('speed'), source.current_mana, ice.stat('speed'), opponent.stat('speed')),
                             (4, 5, ally_speed, enemy_speed - 1))
            self.assertEqual((ice.current_mana, opponent.current_mana), (1, 1))
            self.advance(world, opponent)
            self.assertEqual(opponent.get_skill('defend_twice').mana_cost_for_payload(world, opponent, buff), 2)
            with self.assertRaises(core.ActionError):
                world.perform_action(buff)
            self.assertEqual(opponent.current_mana, 1)
            return dict(real_weather='寒霜', actual_owner_speed=source.stat('speed'), actual_ice_ally_speed=ice.stat('speed'),
                        enemy_speed=opponent.stat('speed'), real_opponent_insufficient_for_fee=2, weather_cost=0)

        self.compare_active(board, owner, weather, finish, real_clear_control_paid_one_and_made_guard=True)

    def standard_preserves_clear_weather_when_frost_would_remove_allied_affordable_action(self):
        board, owner, ally, _ = self.weather_choice_board(allies_affected=True)
        weather = self.skill(owner, 'frost_weather')
        intended = self.skill(ally, 'defend_twice', target_unit_id=ally.unit_id)
        self.assertEqual(ally.get_skill('defend_twice').mana_cost_for_payload(board, ally, intended), 1)
        self.save_board(board, owner, '30单位。己方其余均非冰，立即开寒霜会让下一位友方的1魔正式守*2付不起。')
        ice = self.restore()
        actor = ice.get_unit(ally.unit_id)
        self.play(ice, weather)
        self.advance(ice, actor)
        with self.assertRaises(core.ActionError):
            ice.perform_action(intended)
        self.assertEqual(actor.current_mana, 1)

        def finish(world, first):
            actor = world.get_unit(ally.unit_id)
            if first.get('type') != 'end_turn':
                self.play(world, first)
            self.advance(world, actor)
            before_guard, before_mana = actor.stat('defense'), actor.current_mana
            self.play(world, intended)
            return dict(frost_present=world.has_weather('寒霜'), actual_ally_cost=before_mana - actor.current_mana,
                        actual_ally_guard_increase=actor.stat('defense') - before_guard)

        retain = dict(type='end_turn')
        expected = finish(board, retain)
        self.assertEqual(expected, dict(frost_present=False, actual_ally_cost=1, actual_ally_guard_increase=1))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=retain, manual_result=expected, real_early_frost_refused_ally=True, standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=retain, manual_result=expected, real_early_frost_refused_ally=True, standard=choice,
                      standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

    def standard_full_six_cell_ice_thorn_prefers_two_real_high_mana_targets_to_equal_empty_line(self):
        owner = create_hero('excel_r216', 1)
        rich_near, rich_sixth, empty_near, empty_sixth, reserve = [create_hero('bard', 2) for _ in range(5)]
        board = self.frosted_board([(owner, 5, 5), (rich_near, 10, 5), (rich_sixth, 12, 5),
                                    (empty_near, 10, 6), (empty_sixth, 12, 6), (reserve, 15, 12)],
                                   (owner, rich_near, rich_sixth, empty_near, empty_sixth, reserve))
        rich = (rich_near, rich_sixth)
        empty = (empty_near, empty_sixth)
        for opponent in (*rich, *empty):
            opponent.current_hp, opponent.max_health, opponent.base_stats.defense = 8, 8, 4
            opponent.current_mana = 4 if opponent in rich else 0
        owner.current_mana = reserve.current_mana = 0
        code = 'ice_thorn'
        hand, foil = [self.skill(owner, code, cells=[dict(x=x, y=y) for x in range(7, 13)]) for y in (5, 6)]
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [unit.unit_id for unit in rich])
        self.assertCountEqual(board.build_queued_action(foil).target_unit_ids, [unit.unit_id for unit in empty])
        self.assertEqual(board.build_queued_action(hand).target_cells[-1], Position(12, 5))
        self.save_board(board, owner, '两条合法六格直线各两敌，第六格各一敌。两线敌人血量守备一致，只有一条线的敌人各有4当前魔。')

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual(action.get('skill_code'), code)
            declared = world.build_queued_action(action)
            self.assertEqual(len(declared.target_cells), 6)
            self.play(world, action)
            values = {unit.unit_id: (world.get_unit(unit.unit_id).current_hp,
                                     world.get_unit(unit.unit_id).current_mana) for unit in (*rich, *empty)}
            self.assertEqual((source.current_mana, source.get_skill(code).cooldown_remaining), (0, 3))
            return dict(actual_targets=sorted(declared.target_unit_ids),
                        rich_remaining_magic=[values[unit.unit_id][1] for unit in rich],
                        empty_remaining_magic=[values[unit.unit_id][1] for unit in empty],
                        recorded_hp_loss=sum(8 - values[unit_id][0] for unit_id in declared.target_unit_ids),
                        cooldown=3)

        alternate = finish(self.restore(), foil)
        self.assertEqual(alternate['rich_remaining_magic'], [4, 4])
        expected = finish(board, hand)
        self.assertEqual(expected['rich_remaining_magic'], [0, 0])
        self.assertEqual(expected['recorded_hp_loss'], alternate['recorded_hp_loss'])
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, real_empty_line=foil, actual_empty_line_result=alternate,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, real_empty_line=foil, actual_empty_line_result=alternate,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

    def gale_choice_board(self, *, paid=False):
        owner, bystander = [create_hero(code, 1) for code in ('excel_r216', 'bard')]
        east = [create_hero('bard', 2) for _ in range(4)]
        north = [create_hero('bard', 2) for _ in range(2)]
        spare, reserve = [create_hero('bard', 2) for _ in range(2)]
        friend_cell = (3, 13) if paid else (4, 3)
        spare_cell = (5, 11) if paid else (15, 4)
        board = self.frosted_board([(owner, 5, 5), (bystander, *friend_cell), (spare, *spare_cell), (reserve, 15, 12),
                                    *((unit, x, y) for unit, (x, y) in zip(east, ((8, 5), (9, 5), (8, 6), (9, 6)))),
                                    (north[0], 5, 2), (north[1], 6, 3)],
                                   (owner, *east, *north, spare, reserve, bystander))
        owner.current_mana = 1.5 if paid else 0
        for target in (*east, *north, bystander):
            target.current_hp, target.max_health, target.current_mana = 8, 8, 0
            target.base_stats.speed = target.base_stats.defense = 2 if target in east else 4
            target.physical_immunity = True
        east[0].shields = east[1].shields = 1
        spare.current_mana, spare.current_hp = (2 if paid else 0), 8
        return board, owner, east, north, bystander, spare

    @staticmethod
    def gale_layers(unit):
        return sum(status.name == '冰霜狂风' for status in unit.statuses)

    def gale_cast(self, owner, horizontal):
        cells = ([dict(x=x, y=y) for y in range(4, 8) for x in range(7, 11)] if horizontal else
                 [dict(x=x, y=y) for y in range(1, 5) for x in range(4, 8)])
        return self.skill(owner, 'frost_gale', cells=cells)

    def observe_gale(self, world, action, owner, east, north, bystander):
        source = world.get_unit(owner.unit_id)
        self.assertEqual(action.get('skill_code'), 'frost_gale')
        packet = world.build_queued_action(action)
        initial = source.current_mana
        self.play(world, action)

        def state(unit):
            target = world.get_unit(unit.unit_id)
            return dict(hp=target.current_hp, speed=target.stat('speed'), guard=target.stat('defense'),
                        shields=target.total_shields(), stacks=self.gale_layers(target))

        return dict(real_receivers=sorted(packet.target_unit_ids), area_size=len(packet.target_cells),
                    east=[state(unit) for unit in east], north=[state(unit) for unit in north],
                    friend=state(bystander), real_fee=initial - source.current_mana,
                    count=source.get_skill('frost_gale').uses_this_turn)

    def standard_free_gale_breaks_shields_and_controls_four_without_harming_ally(self):
        board, owner, east, north, bystander, _ = self.gale_choice_board()
        hand, unsafe = self.gale_cast(owner, True), self.gale_cast(owner, False)
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [unit.unit_id for unit in east])
        self.assertCountEqual(board.build_queued_action(unsafe).target_unit_ids, [unit.unit_id for unit in (*north, bystander)])
        self.assertEqual(owner.get_skill('frost_gale').mana_cost_for_payload(board, owner, hand), 0)
        self.save_board(board, owner, '零魔时四格龙的真实4×4寒风命中四敌，破两面盾而无伤扣减。另一路会减益朋友。')

        def finish(world, action):
            return self.observe_gale(world, action, owner, east, north, bystander)

        harmful = finish(self.restore(), unsafe)
        self.assertEqual(harmful['friend'], dict(hp=8, speed=3, guard=3, shields=0, stacks=1))
        expected = finish(board, hand)
        self.assertEqual((expected['area_size'], expected['east'], expected['friend']['stacks'], expected['real_fee']),
                         (16, [dict(hp=8, speed=1, guard=1, shields=0, stacks=1)] * 4, 0, 0))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, legal_unsafe=unsafe, real_unsafe_result=harmful,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, legal_unsafe=unsafe, real_unsafe_result=harmful,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

    def standard_paid_gale_reduces_fresh_speed_and_guard_instead_of_restacking_capped_targets(self):
        board, owner, east, north, bystander, spare = self.gale_choice_board(paid=True)
        preempt = self.skill(owner, 'ice_thorn', cells=[dict(x=5, y=y) for y in range(7, 13)])
        self.assertEqual(board.build_queued_action(preempt).target_unit_ids, [spare.unit_id])
        self.play(board, preempt)
        self.assertEqual(spare.current_mana, 0)
        repeat, hand = self.gale_cast(owner, True), self.gale_cast(owner, False)
        self.play(board, repeat)
        self.assertEqual([(unit.stat('speed'), unit.stat('defense'), self.gale_layers(unit)) for unit in east], [(1, 1, 1)] * 4)
        self.assertEqual(owner.get_skill('frost_gale').mana_cost_for_payload(board, owner, hand), 1.5)
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [unit.unit_id for unit in north])
        self.save_board(board, owner, '本轮寒刺已作正式清魔，东区四敌已用免费寒风降到速守下限。还剩1.5魔，付费另向两敌能真正降低速守，同区叠层当前无变化。')

        def finish(world, action):
            return self.observe_gale(world, action, owner, east, north, bystander)

        capped = finish(self.restore(), repeat)
        self.assertEqual((capped['east'], capped['north'][0]['stacks'], capped['real_fee']),
                         ([dict(hp=8, speed=1, guard=1, shields=0, stacks=2)] * 4, 0, 1.5))
        expected = finish(board, hand)
        self.assertEqual((expected['north'], expected['east'][0]['stacks'], expected['real_fee'], expected['count']),
                         ([dict(hp=8, speed=3, guard=3, shields=0, stacks=1)] * 2, 1, 1.5, 2))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, capped_repeat=repeat, actual_capped_repeat=capped,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, capped_repeat=repeat, actual_capped_repeat=capped,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

