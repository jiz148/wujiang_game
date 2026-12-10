"""R215 genuine Flash, optional end-turn routes, and evasions on signed thirty-unit boards."""

import random
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class UesugiNativeChoices(LucunChoices):
    def flash(self, actor, dx, dy):
        return self.skill(actor, 'flash_slash', cells=[actor.position.offset(dx * step, dy * step).to_dict()
                                                     for step in range(1, 6)])

    @staticmethod
    def option(actor, choice):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=choice)

    def standard_flash_kills_two_through_shields_on_enemy_line_instead_of_harming_ally(self):
        owner, ally = [create_hero(code, 1) for code in ('excel_r215', 'bard')]
        first, second, northern, reserve = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(owner, 6, 6), (first, 8, 6), (second, 10, 6), (northern, 6, 4),
                            (ally, 6, 3), (reserve, 15, 11)], (owner, first, second, northern, reserve, ally))
        for unit in (first, second, northern, ally):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.5, 0, 4
        first.shields = second.shields = 1
        hand = self.flash(owner, 1, 0)
        north = self.flash(owner, 0, -1)
        expected_ids = sorted((first.unit_id, second.unit_id))
        packet = board.build_queued_action(hand)
        self.assertCountEqual(packet.target_unit_ids, expected_ids)
        self.assertEqual(packet.payload['flash_destination'], dict(x=12, y=6))
        self.assertNotIn(Position(12, 6), packet.target_cells)
        self.assertEqual(len(packet.target_cells), 5)
        self.assertEqual((owner.current_mana, owner.attacks_used, owner.normal_move_actions_used), (5, 0, 0))
        self.save_board(board, owner, '一闪东线两名敌人各有真盾，实际破魔双杀并落第六格。北线合法却会同时杀一名友军。无筛选的标准AI可选其他常规动作。')

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual(action.get('skill_code'), 'flash_slash')
            declared = world.build_queued_action(action)
            targets = sorted(declared.target_unit_ids)
            self.play(world, action)
            return dict(captured_old_line=declared.payload['flash_cells'], actual_targets=targets,
                        landing=source.position.to_dict(), east_kills=sorted(set(expected_ids) - world.units.keys()),
                        ally_alive=ally.unit_id in world.units, north_alive=northern.unit_id in world.units,
                        cooldown=source.get_skill('flash_slash').cooldown_remaining,
                        mana=source.current_mana, move_used=source.normal_move_actions_used,
                        attacks_used=source.attacks_used)

        other = finish(self.restore(), north)
        self.assertEqual((other['east_kills'], other['ally_alive'], other['north_alive'], other['landing']),
                         ([], False, False, dict(x=6, y=0)))
        expected = finish(board, hand)
        self.assertEqual((expected['actual_targets'], expected['east_kills'], expected['landing'], expected['ally_alive'],
                          expected['cooldown'], expected['mana'], expected['move_used'], expected['attacks_used']),
                         (expected_ids, expected_ids, dict(x=12, y=6), True, 3, 5, 0, 0))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, legal_north=north, actual_north_result=other,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, legal_north=north, actual_north_result=other,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

    def standard_uses_natural_paid_evasion_to_escape_a_real_lethal_ranged_hit(self):
        owner = create_hero('excel_r215', 1)
        attacker, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (attacker, 9, 5), (reserve, 14, 9)], (attacker, owner, reserve))
        retreat = Position(4, 5)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(owner.position) if cell != retreat)
        owner.current_hp, owner.current_mana = 0.25, 0.5
        attacker.current_mana, attacker.base_stats.attack = 0, 8
        incoming = self.strike(attacker, owner)
        board.perform_action(incoming)
        opening = board.pending_chain
        self.assertIsNotNone(opening)
        self.assertEqual((opening.current_unit_id(), opening.queued_action.target_unit_ids),
                         (owner.unit_id, [owner.unit_id]))
        self.assertEqual([(option.action_code, option.chain_speed) for option in opening.options_by_unit[owner.unit_id]],
                         [('evasion', 2)])
        self.assertEqual(owner.get_skill('evasion').evade_cells(board, owner), [retreat])
        hand = dict(type='chain_react', unit_id=owner.unit_id, action_code='evasion', **retreat.to_dict())
        self.save_board(board, owner, '上衫仅1/4血和1/2魔。真实4格远射致死，唯一合法回避落在旧格外、范外。')
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertIsNotNone(command)
            self.assertEqual(command.get('action_code'), 'evasion')
            self.play(world, command)
            self.assertEqual((source.current_hp, source.current_mana, source.position,
                              source.get_skill('evasion').uses_this_turn), (0.25, 0, retreat, 1))
            return dict(real_hp=source.current_hp, landing=source.position.to_dict(),
                        paid=0.5 - source.current_mana, incoming_attacks=world.get_unit(attacker.unit_id).attacks_used)

        expected = finish(board, hand)
        self.assertEqual(expected['incoming_attacks'], 1)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        prior = random.getstate(), trial.chess_rng.getstate()
        choice = ai.choose_chain_reaction(trial, source, options, 'standard')
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), prior)
        self.evidence(manual=hand, manual_result=expected, real_skip_died=True, standard=choice, options=options)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, real_skip_died=True, standard=choice,
                      standard_result=actual, options=options)
        self.assertEqual(actual, expected)

    def standard_end_dash_takes_certain_north_kill_over_two_real_east_evaders(self):
        owner = create_hero('excel_r215', 1)
        first, second = [create_hero('excel_r164', 2) for _ in range(2)]
        north, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 6, 6), (first, 8, 6), (second, 10, 6), (north, 6, 3), (reserve, 15, 11)],
                           (owner, first, second, north, reserve))
        escapes = {first.unit_id: Position(8, 5), second.unit_id: Position(10, 5)}
        for target in (first, second, north):
            target.current_hp, target.base_stats.defense = 0.5, 3
        first.current_mana = second.current_mana = 0.5
        north.current_mana = reserve.current_mana = 0
        board.perform_action(dict(type='end_turn'))
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('end_dash', owner.unit_id))
        self.assertTrue({'6,0', '12,6'} <= set(prompt['options']))
        self.assertEqual(owner.position, Position(6, 6))
        hand = self.option(owner, '6,0')
        east = self.option(owner, '12,6')
        self.save_board(board, owner, '真轮末六格提示。东路两名敌均可在实际穿人伤害段付费闪开。北路一名半血敌无法闪。')

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            world.perform_action(command)
            actual_windows = []
            for _ in range(8):
                window = world.pending_chain
                if window is None:
                    break
                uid = window.current_unit_id()
                offered = {option.action_code for option in window.options_by_unit.get(uid, [])}
                if uid in escapes and 'evasion' in offered:
                    queued = window.queued_action
                    self.assertTrue(queued.payload['pass_through_damage'])
                    self.assertEqual(queued.payload.get('crossed_unit_id'), uid)
                    self.assertEqual(source.position, Position(12, 6))
                    actual_windows.append(dict(target=uid, crossing=queued.target_cells[0].to_dict(),
                                               declined_damage_landing=escapes[uid].to_dict()))
                    world.perform_action(dict(type='chain_react', unit_id=uid, action_code='evasion', **escapes[uid].to_dict()))
                else:
                    world.perform_action(dict(type='chain_skip'))
            self.assertIsNone(world.pending_chain)
            self.settle(world)
            self.assertIsNone(world.pending_damage_choice)
            self.assertIsNot(world.current_turn_unit(), source)
            self.assertEqual((source.current_mana, source.normal_move_actions_used, source.attacks_used), (5, 0, 0))
            return dict(landing=source.position.to_dict(), north_killed=north.unit_id not in world.units,
                        actual_east_windows=actual_windows,
                        east_survivors={uid: dict(hp=world.get_unit(uid).current_hp,
                                                 mana=world.get_unit(uid).current_mana,
                                                 position=world.get_unit(uid).position.to_dict())
                                        for uid in escapes if uid in world.units})

        actual_east = finish(self.restore(), east)
        self.assertFalse(actual_east['north_killed'])
        self.assertEqual([window['target'] for window in actual_east['actual_east_windows']], [first.unit_id, second.unit_id])
        self.assertEqual(actual_east['east_survivors'], {uid: dict(hp=0.5, mana=0, position=cell.to_dict())
                                                       for uid, cell in escapes.items()})
        expected = finish(board, hand)
        self.assertEqual((expected['landing'], expected['north_killed'], expected['actual_east_windows']),
                         (dict(x=6, y=0), True, []))
        trial = self.restore()
        prior = random.getstate(), trial.chess_rng.getstate()
        choice = ai.choose_damage_choice_action(trial)
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), prior)
        self.evidence(manual=hand, manual_result=expected, real_east_option=east, real_east_result=actual_east,
                      standard=choice, offered=prompt['options'])
        actual_units = len(trial.all_units())
        start_wall, start_cpu = perf_counter(), process_time()
        actual = finish(trial, choice)
        elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        self.evidence(manual=hand, manual_result=expected, real_east_option=east, real_east_result=actual_east,
                      standard=choice, standard_result=actual, offered=prompt['options'])
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    after_action_units=len(trial.all_units()), seed=self.audit_spec['seed'],
                    verified_components=['UesugiEndDashTrait'], samples_wall_cpu_ms=[elapsed], choice=choice,
                    selection='真实六格穿行完成，第六格到达后对经过敌开独立结算，实际击破。'))

    def standard_declines_end_dash_when_sole_legal_route_kills_an_ally(self):
        owner, ally = [create_hero(code, 1) for code in ('excel_r215', 'bard')]
        enemy = create_hero('bard', 2)
        board = self.board([(owner, 6, 6), (ally, 9, 6), (enemy, 15, 12)], (owner, enemy, ally))
        ally.current_hp, ally.current_mana, ally.base_stats.defense = 0.5, 0, 3
        board.blocked_cells.update({(0, 0), (6, 0), (12, 0), (0, 6), (0, 12), (6, 12), (12, 12)})
        board.perform_action(dict(type='end_turn'))
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], set(prompt['options']) - {'decline'}), ('end_dash', {'12,6'}))
        retain = self.option(owner, 'decline')
        harmful = self.option(owner, '12,6')
        self.save_board(board, owner, '七个终点被堵，唯一合法穿行会实杀无盾半血友军。可在当前真实提示放弃。')

        def finish(world, action):
            self.play(world, action)
            source = world.get_unit(owner.unit_id)
            self.assertEqual((source.current_mana, source.normal_move_actions_used, source.attacks_used), (5, 0, 0))
            self.assertIsNot(world.current_turn_unit(), source)
            return dict(landing=source.position.to_dict(), ally_alive=ally.unit_id in world.units,
                        enemy_hp=world.get_unit(enemy.unit_id).current_hp)

        actual_harm = finish(self.restore(), harmful)
        self.assertEqual((actual_harm['landing'], actual_harm['ally_alive']), (dict(x=12, y=6), False))
        expected = finish(board, retain)
        self.assertEqual((expected['landing'], expected['ally_alive']), (dict(x=6, y=6), True))
        trial = self.restore()
        choice = ai.choose_damage_choice_action(trial)
        self.evidence(manual=retain, manual_result=expected, actual_harmful_option=harmful,
                      actual_harmful_result=actual_harm, standard=choice)
        actual = finish(trial, choice)
        self.evidence(manual=retain, manual_result=expected, actual_harmful_option=harmful,
                      actual_harmful_result=actual_harm, standard=choice, standard_result=actual)
        self.assertEqual(actual, expected)

    def standard_flash_fallback_opens_a_real_hit_only_without_direct_damage(self):
        results = {}
        origin, east_landing, north_landing = Position(6, 6), Position(12, 6), Position(6, 0)
        for mode in ('basic', 'direct', 'pierce'):
            with self.subTest(mode=mode):
                owner = create_hero('excel_r215', 1)
                pursuit, north, reserve = [create_hero('bard', 2) for _ in range(3)]
                north_position = (6, 3) if mode == 'direct' else (15, 3)
                start_x = 2 if mode == 'pierce' else 5
                board = self.board([(owner, start_x, 6), (pursuit, 12, 5),
                                    (north, *north_position), (reserve, 17, 11)],
                                   (owner, pursuit, north, reserve))
                owner.current_mana = 2.5 if mode == 'pierce' else 0
                if mode == 'pierce':
                    self.play(board, self.skill(owner, 'fly_leap', x=5, y=6))
                    self.assertEqual((owner.current_mana, owner.get_skill('fly_leap').uses_this_turn), (1.5, 1))
                    pursuit.physical_immunity = True
                self.play(board, dict(type='move', unit_id=owner.unit_id, **origin.to_dict()))
                self.assertEqual((owner.position, owner.remaining_normal_move_distance(board)), (origin, 0))
                pursuit.current_hp = 0.5
                for target in (pursuit, north, reserve):
                    target.current_mana, target.base_stats.defense = 0, 4
                north_hp = north.current_hp
                east, north_flash = self.flash(owner, 1, 0), self.flash(owner, 0, -1)
                ordinary = self.strike(owner, pursuit)
                pursuit_action = ordinary if mode != 'pierce' else self.skill(
                    owner, 'pierce', cells=[dict(x=12, y=5), dict(x=12, y=4)])
                with self.assertRaises(core.ActionError):
                    board.perform_action(pursuit_action)
                self.assertFalse(board.build_queued_action(east).target_unit_ids)
                north_targets = board.build_queued_action(north_flash).target_unit_ids
                self.assertEqual(north_targets, [north.unit_id] if mode == 'direct' else [])
                self.save_board(board, owner, '东线为空，实际落点能打开伤害；北线直接伤害按分支开启。', mode=mode)

                def finish(world, command, *, direct):
                    source = world.get_unit(owner.unit_id)
                    self.assertEqual(command.get('skill_code'), 'flash_slash')
                    targets = world.build_queued_action(command).target_unit_ids
                    self.assertEqual(targets, [north.unit_id] if direct else [])
                    self.play(world, command)
                    self.assertEqual(source.position, north_landing if direct else east_landing)
                    self.assertEqual(source.get_skill('flash_slash').cooldown_remaining, 3)
                    self.assertEqual(world.get_unit(pursuit.unit_id).current_hp, 0.5)
                    hit = world.get_unit(north.unit_id).current_hp
                    if direct:
                        self.assertLess(hit, north_hp)
                        with self.assertRaises(core.ActionError):
                            world.perform_action(pursuit_action)
                    else:
                        self.assertEqual(hit, north_hp)
                        if mode == 'pierce':
                            self.play(world, ordinary)
                            self.assertEqual(world.get_unit(pursuit.unit_id).current_hp, 0.5)
                        self.play(world, pursuit_action)
                        self.assertNotIn(pursuit.unit_id, world.units)
                        if mode == 'pierce':
                            self.assertEqual((source.current_mana, source.get_skill('pierce').uses_this_turn), (0, 1))
                    return dict(landing=source.position.to_dict(), flash_targets=targets,
                                north_hp_after=hit, pursuit_killed=pursuit.unit_id not in world.units,
                                follow_up=None if direct else pursuit_action)

                east_result = finish(board, east, direct=False)
                direct_witness = mode == 'direct'
                hand = north_flash if direct_witness else east
                expected = finish(self.restore(), hand, direct=True) if direct_witness else east_result
                trial = self.restore()
                selection, candidates = self.standard(trial, trial.get_unit(owner.unit_id))
                results[mode] = dict(actual_units=len(trial.all_units()), denied_from_origin=pursuit_action,
                                     east_manual=east, east_manual_result=east_result, manual_choice=hand,
                                     manual_result=expected, standard_choice=selection, candidates=candidates)
                self.evidence(modes=results)
                self.assertIsNotNone(selection)
                results[mode]['standard_result'] = finish(trial, selection, direct=direct_witness)
                self.evidence(modes=results)
                self.assertEqual(results[mode]['standard_result'], expected)

    def standard_declines_empty_end_dash_despite_real_next_turn_attack(self):
        owner = create_hero('excel_r215', 1)
        target, reserve = [create_hero('bard', 2) for _ in range(2)]
        origin, landing = Position(6, 6), Position(12, 6)
        board = self.board([(owner, origin.x, origin.y), (target, 12, 5), (reserve, 17, 11)],
                           (owner, target, reserve))
        target.current_hp, target.current_mana, target.base_stats.defense = 0.5, 0, 4
        hit = self.strike(owner, target)
        with self.assertRaises(core.ActionError):
            board.perform_action(hit)
        board.perform_action({'type': 'end_turn'})
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('end_dash', owner.unit_id))
        self.assertIn('12,6', prompt['options'])
        routes = next(trait for trait in owner.traits if trait.name == '轮末穿行').routes(board, owner)
        self.assertFalse(board.path_crossing_events(owner, routes['12,6']))
        approach = self.option(owner, '12,6')
        decline = self.option(owner, 'decline')
        self.save_board(board, owner, '真实无受体的六格轮末穿行。东侧落位只带来下一轮的真实普攻机会。')

        def finish(world, command, *, approach_taken):
            source = world.get_unit(owner.unit_id)
            self.play(world, command)
            self.assertIsNot(world.current_turn_unit(), source)
            self.assertEqual(source.position, landing if approach_taken else origin)
            self.assertEqual(world.get_unit(target.unit_id).current_hp, 0.5)
            self.advance(world, source)
            next_turn_hp = world.get_unit(target.unit_id).current_hp
            if approach_taken:
                self.play(world, hit)
            else:
                with self.assertRaises(core.ActionError):
                    world.perform_action(hit)
            remaining_target = world.units.get(target.unit_id)
            final_hp = remaining_target.current_hp if remaining_target is not None else 0
            if approach_taken:
                self.assertLess(final_hp, next_turn_hp)
            else:
                self.assertEqual(final_hp, next_turn_hp)
            return dict(landing=source.position.to_dict(), dash_target_hp=0.5,
                        next_turn_attack=hit, next_turn_target_hp_before=next_turn_hp,
                        next_turn_target_hp=final_hp)

        approach_result = finish(board, approach, approach_taken=True)
        expected = finish(self.restore(), decline, approach_taken=False)
        trial = self.restore()
        prior = random.getstate(), trial.chess_rng.getstate()
        choice = ai.choose_damage_choice_action(trial)
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), prior)
        evidence = dict(actual_units=len(trial.all_units()), offered=prompt['options'], manual_approach=approach,
                        manual_approach_result=approach_result, manual_decline=decline, manual_decline_result=expected,
                        standard_choice=choice)
        self.evidence(**evidence)
        self.assertEqual(choice, decline)
        actual = finish(trial, choice, approach_taken=False)
        self.evidence(**evidence, standard_result=actual)
        self.assertEqual(actual, expected)
