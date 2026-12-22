"""R217 actual paid Evasion and native flight Standard choices at thirty units."""

from pathlib import Path
import random
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.heroes.common import FlyingTrait, StatModifierStatus
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class JoeEvasionFlight(LucunChoices):
    @staticmethod
    def evade(owner, destination):
        return dict(type='chain_react', unit_id=owner.unit_id, action_code='evasion',
                    **destination.to_dict())

    @staticmethod
    def walk(owner, destination, path=()):
        move = dict(type='move', unit_id=owner.unit_id, **destination.to_dict())
        if path:
            move['path'] = [cell.to_dict() for cell in path]
        return move

    def standard_evasion_leaves_real_lethal_enemy_area_in_the_safe_direction(self):
        joe, attacker, reserve = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('excel_r216', 2), ('bard', 2)))
        start, safe, unsafe = Position(5, 5), Position(4, 5), Position(6, 5)
        world = self.board([(joe, start.x, start.y), (attacker, 9, 5), (reserve, 14, 9)],
                           (attacker, joe, reserve))
        world.blocked_cells.update((cell.x, cell.y) for cell in world.neighbors(start)
                                   if cell not in (safe, unsafe))
        joe.current_hp, joe.current_mana = 0.25, 0.5
        attacker.current_mana = 2
        footprint = [Position(x, y) for x in (5, 6) for y in (5, 6)]
        incoming = self.skill(attacker, 'remote_dragon_breath',
                              cells=[cell.to_dict() for cell in footprint])
        world.perform_action(incoming)
        window = world.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual((window.current_unit_id(), window.queued_action.target_unit_ids),
                         (joe.unit_id, [joe.unit_id]))
        self.assertCountEqual(window.queued_action.target_cells, footprint)
        self.assertEqual([(choice.action_code, choice.chain_speed)
                          for choice in window.options_by_unit[joe.unit_id]], [('evasion', 2)])
        self.assertCountEqual(joe.get_skill('evasion').evade_cells(world, joe), [safe, unsafe])
        self.save_board(world, joe, 'joe-evasion-lethal-area-leave-footprint')

        hand = self.evade(joe, safe)
        wrong_direction = self.evade(joe, unsafe)
        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(joe.unit_id, skipped.units)
        trapped = self.restore()
        self.play(trapped, wrong_direction)
        self.assertNotIn(joe.unit_id, trapped.units)

        def finish(board, reaction):
            owner = board.get_unit(joe.unit_id)
            self.play(board, reaction)
            self.assertIn(owner.unit_id, board.units)
            return dict(landing=owner.position.to_dict(), hp=owner.current_hp,
                        mana=owner.current_mana, evasion_uses=owner.get_skill('evasion').uses_this_turn,
                        enemy_mana=board.get_unit(attacker.unit_id).current_mana)

        expected = finish(world, hand)
        self.assertEqual(expected, dict(landing=safe.to_dict(), hp=0.25, mana=0, evasion_uses=1,
                                        enemy_mana=0))
        trial = self.restore()
        owner = trial.get_unit(joe.unit_id)
        options = trial.reaction_snapshot_for(owner)['actions']
        prior = random.getstate(), trial.chess_rng.getstate()
        wall, cpu = perf_counter(), process_time()
        selected = ai.choose_chain_reaction(trial, owner, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), prior)
        details = dict(incoming=incoming, manual=hand, manual_result=expected, standard=selected,
                       away_from_area=safe.to_dict(), within_area=unsafe.to_dict(),
                       skip_was_lethal=True, legal_wrong_direction_was_lethal=True, options=options)
        self.evidence(**details)
        self.assertIsNotNone(selected)
        self.assertEqual(tuple(selected.get(key) for key in ('type', 'unit_id', 'action_code', 'x', 'y')),
                         tuple(hand[key] for key in ('type', 'unit_id', 'action_code', 'x', 'y')))
        actual = finish(trial, selected)
        self.evidence(**details, standard_result=actual)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                    candidates=2, option_count=len(options), seed=self.audit_spec['seed'],
                    choice=selected, samples_wall_cpu_ms=[elapsed], verified_components=['evasion'],
                    selection='标准回避比较两个真实落点，仅离开已声明2×2时免于致死。'))

    def standard_flight_crosses_occupied_ground_and_terrain_to_real_lethal_attack(self):
        joe, victim, reserve = (create_hero(code, side) for code, side in (
            ('excel_r217', 1), ('bard', 2), ('bard', 2)))
        start, landing = Position(2, 4), Position(6, 4)
        screen = [create_hero('bard', 1) for _ in range(9)]
        world = self.board([(joe, 2, 4), (victim, 8, 4), (reserve, 14, 9),
                            *((ally, 3, y) for y, ally in enumerate(screen))],
                           (joe, victim, reserve))
        screen_cells = {ally.position for ally in screen}
        terrain = {Position(4, y) for y in range(9)}
        world.special_terrain_cells.update((cell.x, cell.y) for cell in terrain)
        world.blocked_cells.update((6, y) for y in range(9) if y != landing.y)
        joe.current_mana = victim.current_mana = reserve.current_mana = 0
        victim.current_hp, victim.base_stats.defense = 0.5, 3
        victim.magic_immunity = True
        hand = self.walk(joe, landing, [Position(x, 4) for x in range(3, 7)])
        strike = self.strike(joe, victim)
        self.assertEqual((joe.has_flying, joe.normal_move_distance(), joe.targeting_range()), (True, 4, 2))
        for bad in (self.walk(joe, screen[4].position), self.walk(joe, Position(6, 5)),
                    self.walk(joe, Position(7, 4)), strike):
            with self.assertRaises(core.ActionError):
                world.perform_action(bad)
        self.assertEqual((joe.position, joe.normal_move_actions_used, victim.current_hp), (start, 0, 0.5))
        self.save_board(world, joe, 'joe-flight-crosses-occupied-column-and-standable-terrain')

        grounded = self.restore()
        ground_actor = grounded.get_unit(joe.unit_id)
        FlyingTrait.refresh_flight_state(ground_actor, suppressing=True)
        self.assertFalse(ground_actor.has_flying)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(hand)
        self.assertEqual((ground_actor.position, ground_actor.normal_move_actions_used), (start, 0))

        shorter = self.restore()
        short_actor = shorter.get_unit(joe.unit_id)
        self.play(shorter, self.walk(short_actor, Position(5, 4)))
        self.assertEqual(short_actor.position, Position(5, 4))
        with self.assertRaises(core.ActionError):
            shorter.perform_action(strike)
        self.assertEqual(shorter.get_unit(victim.unit_id).current_hp, 0.5)

        def finish(board, move, *, automatic):
            owner = board.get_unit(joe.unit_id)
            self.assertEqual((move.get('type'), move.get('x'), move.get('y')), ('move', landing.x, landing.y))
            paths = []
            native_move = core.Battle.move_unit

            def witness(live, actor, *args, **kwargs):
                context = native_move(live, actor, *args, **kwargs)
                if live is board and actor is owner and not context.via_skill:
                    paths.append(tuple(context.path))
                return context

            self.assertEqual(len(board.all_units()), 30)
            with patch.object(core.Battle, 'move_unit', witness):
                wall, cpu = perf_counter(), process_time()
                self.play(board, move)
                sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            route, = tuple(dict.fromkeys(paths))
            self.assertEqual((len(route), route[0], route[-1]), (5, start, landing))
            self.assertIn(route[1], screen_cells)
            self.assertIn(route[2], terrain)
            self.assertEqual((owner.position, owner.normal_move_actions_used, owner.normal_move_steps_used),
                             (landing, 1, 4))
            self.assertCountEqual([board.get_unit(ally.unit_id).position for ally in screen], screen_cells)
            follow, candidates = self.standard(board, owner) if automatic else (strike, [])
            self.assertEqual((follow.get('type'), follow.get('target_unit_id')), ('attack', victim.unit_id))
            self.play(board, follow)
            self.assertNotIn(victim.unit_id, board.units)
            self.assertEqual((owner.current_mana, owner.attacks_used), (0, 1))
            return dict(route=[cell.to_dict() for cell in route], landing=owner.position.to_dict(),
                        lethal_followup=follow, followup_candidates=candidates), sample

        expected, _ = finish(world, hand, automatic=False)
        trial = self.restore()
        owner = trial.get_unit(joe.unit_id)
        prior = random.getstate(), trial.chess_rng.getstate()
        reports = []
        with prediction_observer(reports.append):
            selected, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), prior)
        candidates = [row for report in reports for row in report['candidates'] if row['actor'] == owner.unit_id]
        actions = candidates[-1]['actions'] if candidates else []
        moves = candidates[-1]['moves'] if candidates else []
        details = dict(manual=hand, manual_result=expected, standard=selected, candidates=actions, move_candidates=moves,
                       unmoved_cannot_attack=True, shortened_cannot_attack=True, grounded_route_rejected=True)
        self.evidence(**details)
        actual, elapsed = finish(trial, selected, automatic=True)
        self.evidence(**details, standard_result=actual)
        self.assertEqual(actual['landing'], expected['landing'])
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, candidates=len(actions) + len(moves),
                    seed=self.audit_spec['seed'], choice=selected, samples_wall_cpu_ms=[elapsed],
                    verified_components=['FlyingTrait'], selection='实际四步飞行跨过占格与可站地形，随后标准普攻击破。'))

    def standard_flight_shortlist_keeps_a_real_feather_fan_angle(self):
        joe, screen, ally = [create_hero(code, 1) for code in ('excel_r217', 'bard', 'bard')]
        first, second, reserve = [create_hero('bard', 2) for _ in range(3)]
        start, useful, misleading = Position(4, 6), Position(8, 6), Position(6, 6)
        world = self.board([(joe, 4, 6), (screen, 5, 6), (ally, 9, 6), (first, 14, 5), (second, 14, 7),
                            (reserve, 18, 13)], (joe, first, second, reserve, ally, screen))
        world.special_terrain_cells.update((5, y) for y in range(2, 11))
        for unit in (joe, first, second, reserve, ally):
            unit.current_mana = 0
        for unit in (first, second, ally):
            unit.current_hp, unit.base_stats.defense = 0.5, 3
            unit.add_status(StatModifierStatus('有限攻势', attack_delta=3, duration=2), source=unit)
        prey = {first.unit_id, second.unit_id}
        manual = self.walk(joe, useful, [Position(x, 6) for x in range(5, 9)])
        poor_move = self.walk(joe, misleading)

        def fan(min_x):
            return self.skill(joe, 'joe_feather_fan', cells=[dict(x=x, y=y) for y in range(3, 10)
                                                           for x in range(min_x, min_x + 7)])

        safe_fan, exposed_fan = fan(10), fan(8)
        with self.assertRaises(core.ActionError):
            world.perform_action(safe_fan)
        self.assertTrue(joe.has_flying)
        self.assertEqual(joe.position, start)

        def coords(cells):
            return {(cell['x'], cell['y']) for cell in cells}

        move_action = next(row for row in world.action_snapshot_for(joe)['actions'] if row['kind'] == 'move')
        legal = [cell for cell in move_action['preview']['cells']
                 if ai.payload_is_legal(world, dict(type='move', unit_id=joe.unit_id, **cell))]
        self.assertGreater(len(legal), 8)
        self.assertTrue(coords([manual, poor_move]) <= coords(legal))
        self.save_board(world, joe, '东飞四格后羽毛扇能同时清除两名敌人的有限攻势并保留友军增益。短飞后同时覆盖两敌必会误清友军增益。')
        grounded = self.restore()
        FlyingTrait.refresh_flight_state(grounded.get_unit(joe.unit_id), suppressing=True)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(manual)

        def finish(board, move, cast, *, friend_safe):
            owner = board.get_unit(joe.unit_id)
            self.assertEqual((move.get('type'), move.get('unit_id')), ('move', owner.unit_id))
            self.play(board, move)
            landing = owner.position
            self.assertEqual(owner.normal_move_actions_used, 1)
            if not friend_safe:
                with self.assertRaises(core.ActionError):
                    board.perform_action(safe_fan)
                skill = owner.get_skill('joe_feather_fan')
                for area in skill.patterns(board, owner):
                    ids = {unit.unit_id for unit in board.effect_units_at_cells(area)}
                    if prey <= ids:
                        self.assertIn(ally.unit_id, ids)
            if cast is None:
                cast, _ = self.standard(board, owner)
            self.assertEqual(cast.get('skill_code'), 'joe_feather_fan')
            frozen = board.build_queued_action(cast)
            self.assertCountEqual(frozen.target_unit_ids, prey if friend_safe else prey | {ally.unit_id})
            self.play(board, cast)
            self.assertEqual([board.get_unit(unit.unit_id).current_hp for unit in (first, second, ally)],
                             [0.5, 0.5, 0.5])
            self.assertEqual([board.get_unit(unit.unit_id).has_status('有限攻势') for unit in (first, second, ally)],
                             [False, False, friend_safe])
            self.assertIn(screen.unit_id, board.units)
            self.assertEqual((owner.current_mana, owner.attacks_used,
                              owner.get_skill('joe_feather_fan').uses_this_turn), (0, 0, 1))
            return dict(landing=landing.to_dict(), fan=cast, enemies_dispelled=sorted(prey),
                        ally_buff_preserved=friend_safe, targets=frozen.target_unit_ids)

        misleading_result = finish(self.restore(), poor_move, exposed_fan, friend_safe=False)
        manual_result = finish(world, manual, safe_fan, friend_safe=True)
        trial = self.restore()
        owner = trial.get_unit(joe.unit_id)
        rng = random.getstate(), trial.chess_rng.getstate()
        reports = []
        with prediction_observer(reports.append):
            choice, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), rng)
        self.assertEqual((owner.position, owner.normal_move_actions_used), (start, 0))
        shortlist, = [row for packet in reports for row in packet.get('move_shortlists', [])
                      if row['actor'] == owner.unit_id]
        scored = [row for packet in reports for row in packet['candidates'] if row['actor'] == owner.unit_id][-1]
        evidence = dict(actual_units=len(trial.all_units()), legal=legal, shortlist=shortlist, standard=choice,
                        manual=manual, manual_result=manual_result, misleading=poor_move,
                        misleading_result=misleading_result, actual_standard_move_scores=scored['moves'])
        self.evidence(**evidence)
        self.assertEqual(coords(shortlist['legal']), coords(legal))
        detailed = coords(shortlist['detailed'])
        self.assertLessEqual(len(shortlist['detailed']), 8)
        self.assertTrue(detailed < coords(legal))
        self.assertEqual(detailed, coords([row['payload'] for row in [*scored['moves'], *scored['actions']]
                                           if row['payload']['type'] == 'move']))
        self.assertIsNotNone(shortlist['offense'])
        reps = [shortlist['offense']]
        if shortlist['retreat'] is not None:
            reps.append(shortlist['retreat'])
        self.assertTrue(coords(reps) <= detailed)
        self.assertIsNotNone(choice)
        evidence['offense_result'] = finish(self.restore(), dict(type='move', unit_id=joe.unit_id,
                                              **shortlist['offense']), safe_fan, friend_safe=True)
        evidence['standard_result'] = finish(trial, choice, None, friend_safe=True)
        self.evidence(**evidence)
