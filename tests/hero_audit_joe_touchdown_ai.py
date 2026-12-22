"""R217 signed thirty-unit Standard choices for an actually stored friendly skill."""

from hero_audit_lucun_wall_choices import LucunChoices, core, create_hero


class JoeTouchdownAI(LucunChoices):
    @staticmethod
    def touchdown(joe, donor, code, **inner):
        return dict(type='skill', unit_id=joe.unit_id, skill_code='joe_touchdown',
                    target_unit_id=donor.unit_id, mimic_skill_code=code, copied_payload=inner)

    @staticmethod
    def square(x, y):
        return [dict(x=column, y=row) for row in (y, y + 1) for column in (x, x + 1)]

    def use_fan_on_separate_foe(self, board, joe, target):
        target.current_hp = target.max_health = 8
        target.current_mana, target.base_stats.defense = 0, 3
        target.shields = 1
        fan = self.skill(joe, 'joe_feather_fan', cells=[dict(x=x, y=y)
                         for x in range(7) for y in range(joe.position.y + 2, joe.position.y + 9)])
        self.assertEqual(board.build_queued_action(fan).target_unit_ids, [target.unit_id])
        self.play(board, fan)
        self.assertEqual((target.current_hp, target.total_shields(),
                          joe.get_skill('joe_feather_fan').uses_this_turn), (8, 0, 1))

    def store_friendly_cast(self, board, joe, donor, command, cost):
        start_hp = joe.current_hp
        start_mana = joe.current_mana
        donor_mana = donor.current_mana
        declaration = board.build_queued_action(command)
        self.assertIn(joe.unit_id, declaration.target_unit_ids)
        self.play(board, command)
        stored = joe.skill_map()['joe_touchdown']
        self.assertEqual((stored.stored_source_id, stored.stored_code),
                         (donor.unit_id, command['skill_code']))
        self.assertEqual((joe.current_hp, joe.current_mana), (start_hp, start_mana))
        self.assertEqual(donor.current_mana, donor_mana - cost)
        self.advance(board, joe)
        self.assertIs(board.current_turn_unit(), joe)
        self.assertEqual(len(board.all_units()), 30)
        return command

    def standard_touchdown_chooses_real_borrowed_two_kills_over_native_one(self):
        joe, donor = (create_hero(code, 1) for code in ('excel_r217', 'excel_r216'))
        first, second, reserve, prep = (create_hero('bard', 2) for _ in range(4))
        board = self.board([(joe, 6, 6), (donor, 3, 6), (first, 8, 5), (second, 9, 6),
                            (reserve, 14, 10), (prep, 2, 9)], (donor, joe, first, second, reserve, prep))
        joe.current_mana = donor.current_mana = 2
        for target in (first, second):
            target.current_hp = 0.5
            target.base_stats.defense = 3
            target.current_mana = 0
            target.physical_immunity = True
        donor_command = self.store_friendly_cast(
            board, joe, donor, self.skill(donor, 'remote_dragon_breath', cells=self.square(5, 6)), 2
        )
        self.use_fan_on_separate_foe(board, joe, prep)
        control = self.touchdown(joe, donor, 'remote_dragon_breath', cells=self.square(8, 5))
        native = self.skill(joe, 'rending', x=8, y=5)
        expected_targets = [first.unit_id, second.unit_id]
        self.assertCountEqual(board.build_queued_action(control).target_unit_ids, expected_targets)
        self.assertEqual(board.build_queued_action(native).target_unit_ids, [first.unit_id])
        self.save_board(board, joe, 'joe-stored-dragon-breath-double')

        def finish(world, command):
            self.play(world, command)
            caster = world.get_unit(joe.unit_id)
            package = caster.skill_map()['joe_touchdown']
            return dict(dead=[unit_id for unit_id in expected_targets if unit_id not in world.units],
                        survivor=reserve.unit_id in world.units, joe_mana=caster.current_mana,
                        stored=[package.stored_source_id, package.stored_code],
                        uses=package.uses_this_turn)

        control_result = finish(board, control)
        foil_result = finish(self.restore(), native)
        self.assertEqual(control_result, dict(dead=expected_targets, survivor=True, joe_mana=0,
                                              stored=[None, None], uses=1))
        self.assertEqual(foil_result['dead'], [first.unit_id])
        trial = self.restore()
        selected, candidates = self.standard(trial, trial.get_unit(joe.unit_id))
        details = dict(donor=donor_command, manual=control, manual_result=control_result,
                       native_alternative=native, native_result=foil_result, standard=selected,
                       candidates=candidates)
        self.evidence(**details)
        self.assertEqual(selected.get('skill_code'), 'joe_touchdown')
        result = finish(trial, selected)
        self.evidence(**details, standard_result=result)
        self.assertEqual(result, control_result)

    def standard_touchdown_sends_one_mana_to_ally_with_imminent_double_kill(self):
        joe, donor, striker = (create_hero(code, 1)
                               for code in ('excel_r217', 'excel_r063', 'excel_r216'))
        first, second, reserve, prep = (create_hero('bard', 2) for _ in range(4))
        board = self.board([(donor, 4, 5), (joe, 5, 5), (striker, 7, 5),
                            (first, 11, 4), (second, 12, 5), (reserve, 15, 10), (prep, 2, 9)],
                           (donor, joe, striker, first, second, reserve, prep))
        joe.current_mana = 2
        donor.current_mana = donor.max_mana()
        striker.current_mana = 1
        for target in (first, second):
            target.current_hp = 0.5
            target.base_stats.defense = 3
            target.current_mana = 0
            target.physical_immunity = True
        donor_command = self.store_friendly_cast(
            board, joe, donor, self.skill(donor, 'add_mana', target_unit_id=joe.unit_id), 1
        )
        self.use_fan_on_separate_foe(board, joe, prep)
        self.assertEqual(donor.max_mana() - donor.current_mana, 1)
        control = self.touchdown(joe, donor, 'add_mana', target_unit_id=striker.unit_id)
        foil = self.touchdown(joe, donor, 'add_mana', target_unit_id=donor.unit_id)
        follow_up = self.skill(striker, 'remote_dragon_breath', cells=self.square(11, 4))
        self.assertEqual(board.build_queued_action(control).target_unit_ids, [striker.unit_id])
        self.assertEqual(board.build_queued_action(foil).target_unit_ids, [donor.unit_id])
        self.save_board(board, joe, 'joe-stored-add-mana-next-owner-threat')

        def finish(world, command):
            caster = world.get_unit(joe.unit_id)
            ordinary_recipient = world.get_unit(donor.unit_id)
            critical_recipient = world.get_unit(striker.unit_id)
            before = ordinary_recipient.current_mana, critical_recipient.current_mana
            self.play(world, command)
            gain = [ordinary_recipient.current_mana - before[0], critical_recipient.current_mana - before[1]]
            after_joe = caster.current_mana
            if world.current_turn_unit() is not critical_recipient:
                self.advance(world, critical_recipient)
            breath = critical_recipient.skill_map()['remote_dragon_breath']
            legal, reason = breath.can_use(world, critical_recipient, follow_up)
            if legal:
                self.assertCountEqual(world.build_queued_action(follow_up).target_unit_ids,
                                      [first.unit_id, second.unit_id])
                self.play(world, follow_up)
            else:
                with self.assertRaises(core.ActionError):
                    world.perform_action(follow_up)
            return dict(gain=gain, joe_mana=after_joe, breath_legal=legal, breath_rejection=reason,
                        dead=[target.unit_id for target in (first, second) if target.unit_id not in world.units],
                        reserve_survives=reserve.unit_id in world.units)

        control_result = finish(board, control)
        foil_result = finish(self.restore(), foil)
        self.assertEqual(control_result['gain'], [0, 1])
        self.assertEqual(control_result['dead'], [first.unit_id, second.unit_id])
        self.assertTrue(control_result['reserve_survives'])
        self.assertEqual((foil_result['gain'], foil_result['dead'], foil_result['breath_legal']),
                         ([1, 0], [], False))
        self.assertEqual((control_result['joe_mana'], foil_result['joe_mana']), (1, 1))
        trial = self.restore()
        selected, candidates = self.standard(trial, trial.get_unit(joe.unit_id))
        details = dict(donor=donor_command, follow_up=follow_up, manual=control, manual_result=control_result,
                       equally_priced_alternative=foil, alternative_result=foil_result,
                       standard=selected, candidates=candidates)
        self.evidence(**details)
        result = finish(trial, selected)
        self.evidence(**details, standard_result=result)
        self.assertEqual(result, control_result)

    def standard_copied_breath_shortlist_preserves_player_regions_and_real_double_kill(self):
        joe, donor, ally = [create_hero(code, 1) for code in ('excel_r217', 'excel_r216', 'bard')]
        first, second, reserve, prep = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(joe, 6, 6), (donor, 3, 6), (ally, 7, 5), (first, 8, 5), (second, 9, 6),
                            (reserve, 14, 10), (prep, 2, 9)], (donor, joe, first, second, reserve, prep, ally))
        code = 'remote_dragon_breath'
        joe.current_mana = donor.current_mana = 2
        for target in (first, second, ally):
            target.current_hp, target.current_mana, target.base_stats.defense = 0.5, 0, 3
            target.physical_immunity = target is not ally
        donor_command = self.store_friendly_cast(board, joe, donor, self.skill(donor, code, cells=self.square(5, 6)), 2)
        self.use_fan_on_separate_foe(board, joe, prep)
        good = self.touchdown(joe, donor, code, cells=self.square(8, 5))
        harmful = self.touchdown(joe, donor, code, cells=self.square(7, 5))
        self.assertCountEqual(board.build_queued_action(good).target_unit_ids, [first.unit_id, second.unit_id])
        self.assertCountEqual(board.build_queued_action(harmful).target_unit_ids, [first.unit_id, ally.unit_id])
        preview = joe.get_skill('joe_touchdown').preview(board, joe)
        donors, = preview['selection']['targets']
        copied, = [entry['action'] for entry in donors['skills'] if entry['code'] == code]
        patterns = copied['preview']['selection']['patterns']

        def key(cells):
            return tuple(sorted((cell['x'], cell['y']) for cell in cells))

        legal = {key(pattern): self.touchdown(joe, donor, code, cells=pattern) for pattern in patterns}
        self.assertEqual(len(legal), 36)
        for payload in legal.values():
            board.build_queued_action(payload)
        self.save_board(board, joe, '远程龙吸的36个原选区均可正式声明。双杀区保全友军，相邻合法区只杀一敌并误伤。')

        def finish(world, command):
            caster = world.get_unit(joe.unit_id)
            self.assertEqual((command.get('skill_code'), command.get('mimic_skill_code')), ('joe_touchdown', code))
            window = world.build_queued_action(command)
            self.play(world, command)
            package = caster.get_skill('joe_touchdown')
            self.assertEqual((caster.current_mana, caster.attacks_used, package.uses_this_turn,
                              package.stored_source_id, package.stored_code), (0, 0, 1, None, None))
            return dict(targets=window.target_unit_ids,
                        enemies_defeated=sorted(unit.unit_id for unit in (first, second) if unit.unit_id not in world.units),
                        ally_survives=ally.unit_id in world.units, paid=2, slot_cleared=True)

        expected = finish(board, good)
        self.assertEqual(expected['enemies_defeated'], sorted((first.unit_id, second.unit_id)))
        self.assertTrue(expected['ally_survives'])
        bad = finish(self.restore(), harmful)
        self.assertEqual((bad['enemies_defeated'], bad['ally_survives']), ([first.unit_id], False))
        trial = self.restore()
        caster = trial.get_unit(joe.unit_id)
        selected, candidates = self.standard(trial, caster)
        detail = [candidate['payload'] for candidate in candidates
                  if candidate['payload'].get('skill_code') == 'joe_touchdown'
                  and candidate['payload'].get('mimic_skill_code') == code]
        shortlisted = {key(payload['copied_payload']['cells']) for payload in detail}
        evidence = dict(actual_units=len(trial.all_units()), donor=donor_command, player_regions=patterns,
                        detailed=detail, manual=good, manual_result=expected, harmful=harmful,
                        harmful_result=bad, standard=selected, standard_candidates=candidates)
        self.evidence(**evidence)
        self.assertEqual(len(shortlisted), len(detail))
        self.assertGreater(len(detail), 0)
        self.assertLessEqual(len(detail), 8)
        self.assertTrue(shortlisted < legal.keys())
        self.assertEqual((caster.current_mana, caster.get_skill('joe_touchdown').stored_code), (2, code))
        self.assertIsNotNone(selected)
        selected_result = finish(trial, selected)
        self.assertCountEqual(selected_result['targets'], expected['targets'])
        self.assertEqual({name: value for name, value in selected_result.items() if name != 'targets'},
                         {name: value for name, value in expected.items() if name != 'targets'})
        outside = self.restore()
        omitted = next(payload for shape, payload in legal.items() if shape not in shortlisted
                       and not outside.build_queued_action(payload).target_unit_ids)
        omitted_result = finish(outside, omitted)
        self.assertEqual((omitted_result['targets'], omitted_result['enemies_defeated'],
                          omitted_result['ally_survives']), ([], [], True))
        self.evidence(**evidence, standard_result=selected_result, omitted_player_cast=omitted,
                      omitted_player_result=omitted_result)

    def standard_copied_breath_distinguishes_a_real_paid_evasion_landing(self):
        joe, donor, evader = [create_hero(code, side) for code, side in
                             (('excel_r217', 1), ('excel_r216', 1), ('excel_r168', 2))]
        stayer, reserve, prep = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(joe, 6, 6), (donor, 3, 6), (evader, 8, 5), (stayer, 8, 6),
                            (reserve, 14, 10), (prep, 2, 9)], (donor, joe, evader, stayer, reserve, prep))
        code = 'remote_dragon_breath'
        joe.current_mana = donor.current_mana = 2
        evader.current_mana, stayer.current_mana = 0.5, 0
        for target in (evader, stayer):
            target.current_hp, target.base_stats.defense, target.physical_immunity = 0.5, 3, True
        origin, escape = core.Position(8, 5), core.Position(9, 5)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(origin)
                                   if cell not in (escape, stayer.position))
        observer_skill = evader.get_skill('evasion')
        self.assertEqual(observer_skill.evade_cells(board, evader), [escape])
        capture = self.store_friendly_cast(board, joe, donor, self.skill(donor, code, cells=self.square(5, 6)), 2)
        self.use_fan_on_separate_foe(board, joe, prep)
        escapes = self.touchdown(joe, donor, code, cells=self.square(7, 5))
        contains = self.touchdown(joe, donor, code, cells=self.square(8, 5))
        identical_recipients = {evader.unit_id, stayer.unit_id}
        for command in escapes, contains:
            self.assertCountEqual(board.build_queued_action(command).target_unit_ids, identical_recipients)
        paid = dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', **escape.to_dict())
        self.save_board(board, joe, '同一敌方双受体的两种原区与同一个实际付费回避。只改变回避落点是否留在选区。')

        def finish(world, command, *, trapped):
            caster, enemy = (world.get_unit(unit.unit_id) for unit in (joe, evader))
            self.assertEqual((command.get('skill_code'), command.get('mimic_skill_code')), ('joe_touchdown', code))
            world.perform_action(command)
            window = world.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual(window.current_unit_id(), enemy.unit_id)
            self.assertIn('evasion', {option.action_code for option in window.options_by_unit[enemy.unit_id]})
            self.assertCountEqual(window.queued_action.target_unit_ids, identical_recipients)
            self.assertEqual(escape in window.queued_action.target_cells, trapped)
            self.play(world, paid)
            actual_landing = enemy.last_position if trapped else enemy.position
            self.assertEqual((actual_landing, enemy.current_mana, enemy.get_skill('evasion').uses_this_turn),
                             (escape, 0, 1))
            self.assertNotIn(stayer.unit_id, world.units)
            self.assertEqual(evader.unit_id not in world.units, trapped)
            self.assertEqual((caster.current_mana, caster.get_skill('joe_touchdown').stored_code), (0, None))
            return dict(selected_area=[cell.to_dict() for cell in window.queued_action.target_cells],
                        actual_evasion=paid, evasion_paid=0.5, escape_in_region=trapped,
                        evader_survives=not trapped, stayer_survives=False)

        west = finish(board, escapes, trapped=False)
        east = finish(self.restore(), contains, trapped=True)
        trial = self.restore()
        selected, candidates = self.standard(trial, trial.get_unit(joe.unit_id))
        regions = [item['payload']['copied_payload']['cells'] for item in candidates
                   if item['payload'].get('skill_code') == 'joe_touchdown'
                   and item['payload'].get('mimic_skill_code') == code]
        evidence = dict(actual_units=len(trial.all_units()), stored_by=capture, manual_west=west,
                        manual_east=east, detailed_regions=regions, standard=selected,
                        detailed_scores=[item['score'] for item in candidates
                                         if item['payload'].get('mimic_skill_code') == code])
        self.evidence(**evidence)
        self.assertLessEqual(len(regions), 8)
        safe = {tuple(sorted(cell.items())) for cell in contains['copied_payload']['cells']}
        self.assertTrue(any({tuple(sorted(cell.items())) for cell in region} == safe for region in regions))
        self.assertIsNotNone(selected)
        actual = finish(trial, selected, trapped=True)
        self.evidence(**evidence, standard_result=actual)
        self.assertCountEqual(actual['selected_area'], east['selected_area'])
