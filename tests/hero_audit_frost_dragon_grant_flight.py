"""R216 full Standard choices for side-wide free Pierce and native Flight."""

import random
from types import SimpleNamespace

from hero_audit_frost_dragon_choices import FrostDragonChoices, Position, core, create_hero
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class FrostDragonGrantFlight(FrostDragonChoices):
    def standard_flying_normal_move_crosses_a_barrier_and_opens_a_real_killing_attack(self):
        dragon, blocker = [create_hero(code, 1) for code in ('excel_r216', 'bard')]
        victim, spare, reserve = [create_hero('bard', 2) for _ in range(3)]
        board = self.frosted_board([(dragon, 4, 5), (blocker, 6, 5), (victim, 11, 5), (spare, 4, 11), (reserve, 15, 13)],
                                   (dragon, victim, spare, reserve, blocker))
        blocked_strip = {Position(6, y) for y in range(board.height) if y != 5}
        board.blocked_cells.update((cell.x, cell.y) for cell in blocked_strip)
        victim.current_hp, victim.current_mana, victim.base_stats.defense = 0.5, 0, 3
        spare.current_mana, spare.max_health, spare.current_hp, spare.physical_immunity = 2, 8, 8, True
        dragon.current_mana = 0
        thorn = self.skill(dragon, 'ice_thorn', cells=[dict(x=4, y=y) for y in range(7, 13)])
        self.assertEqual(board.build_queued_action(thorn).target_unit_ids, [spare.unit_id])
        self.play(board, thorn)
        self.assertEqual((spare.current_mana, dragon.get_skill('ice_thorn').cooldown_remaining), (0, 3))
        hand = dict(type='move', unit_id=dragon.unit_id, x=7, y=5, path=[dict(x=x, y=5) for x in range(5, 8)])
        attack = self.strike(dragon, victim)
        self.assertTrue(dragon.has_flying)
        self.assertNotIn(victim.unit_id, board.basic_attack_target_ids_for_payload(dragon))
        self.save_board(board, dragon, '寒冰之刺刚刚正式清空南敌并进入冷却。飞龙零魔，真正的阻挡单位补上墙列缺口。飞到东侧才够范实际普攻击杀。')

        grounded = self.restore()
        plain = grounded.get_unit(dragon.unit_id)
        FlyingTrait.refresh_flight_state(plain, suppressing=True)
        self.assertFalse(plain.has_flying)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(hand)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(attack)
        self.assertEqual((plain.position, plain.normal_move_actions_used), (Position(4, 5), 0))

        def finish(world, opening):
            source, ally = [world.get_unit(unit.unit_id) for unit in (dragon, blocker)]
            ally_before = (ally.position, ally.current_hp)
            self.assertEqual((opening.get('type'), opening.get('unit_id')), ('move', source.unit_id))
            landing = Position(opening['x'], opening['y'])
            explicit = world.payload_positions(opening, 'path')
            path = ([source.position, *explicit] if explicit else world.find_path(
                source, landing, max_distance=source.remaining_normal_move_distance(world), use_movement_cost=True))
            swept = {cell for step in path[1:-1] for cell in source.footprint_cells_at(step)}
            self.assertTrue(swept.intersection(blocked_strip | {ally.position}))
            self.play(world, opening)
            self.assertEqual((source.position, source.normal_move_actions_used, source.normal_move_steps_used), (landing, 1, 3))
            self.assertTrue(all(cell.x > 6 for cell in world.unit_cells(source)))
            self.assertIn(victim.unit_id, world.basic_attack_target_ids_for_payload(source))
            self.play(world, attack)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((source.attacks_used, source.current_mana, (ally.position, ally.current_hp)), (1, 0, ally_before))
            return dict(real_path=[step.to_dict() for step in path], actual_landing=landing.to_dict(),
                        real_attack=attack, killed=True, grounded_was_blocked=True, mana_spent=0)

        expected = finish(board, hand)
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(dragon.unit_id))
        self.evidence(manual=hand, manual_result=expected, standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual((actual['killed'], actual['actual_landing']['x']), (True, 7))

    def standard_flight_shortlist_keeps_all_legal_moves_with_offense_and_retreat(self):
        dragon, blocker = [create_hero(code, 1) for code in ('excel_r216', 'bard')]
        victim, spare, reserve = [create_hero('bard', 2) for _ in range(3)]
        board = self.frosted_board([(dragon, 4, 5), (blocker, 6, 5), (victim, 11, 5),
                                    (spare, 4, 11), (reserve, 15, 13)],
                                   (dragon, victim, spare, reserve, blocker))
        barrier = {Position(6, y) for y in range(board.height) if y != 5}
        board.blocked_cells.update((cell.x, cell.y) for cell in barrier)
        victim.current_hp, victim.current_mana, victim.base_stats.defense = 0.5, 0, 3
        victim.base_stats.attack, victim.base_stats.speed = 8, 1
        victim.base_stats.attack_range = dragon.targeting_range()
        spare.current_mana, spare.physical_immunity = 2, True
        dragon.current_mana = 0
        thorn = self.skill(dragon, 'ice_thorn', cells=[dict(x=4, y=y) for y in range(7, 13)])
        self.assertEqual(board.build_queued_action(thorn).target_unit_ids, [spare.unit_id])
        self.play(board, thorn)
        self.assertEqual((spare.current_mana, dragon.get_skill('ice_thorn').cooldown_remaining), (0, 3))
        self.assertTrue(dragon.has_flying)
        self.assertFalse(board.has_weather('寒霜'))
        attack = self.strike(dragon, victim)
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)

        def move(cell):
            return dict(type='move', unit_id=dragon.unit_id, **cell)

        def positions(entries):
            return {Position(item['x'], item['y']) for item in entries}

        entry = next(item for item in board.action_snapshot_for(dragon)['actions'] if item['kind'] == 'move')
        legal = [cell for cell in entry['preview']['cells'] if ai.payload_is_legal(board, move(cell))]
        self.assertGreater(len(positions(legal)), 8)
        manual = dict(move(dict(x=7, y=5)), path=[dict(x=x, y=5) for x in range(5, 8)])
        self.save_board(board, dragon, '固定2×2飞行。东侧越阻隔才有普攻击杀，西侧保留至少一处可实走的安全落点。')
        grounded = self.restore()
        grounded_dragon = grounded.get_unit(dragon.unit_id)
        FlyingTrait.refresh_flight_state(grounded_dragon, suppressing=True)
        self.assertFalse(grounded_dragon.has_flying)
        with self.assertRaises(core.ActionError):
            grounded.perform_action(manual)

        def settle_move(world, action):
            source, ally = [world.get_unit(unit.unit_id) for unit in (dragon, blocker)]
            self.assertEqual((action.get('type'), action.get('unit_id')), ('move', source.unit_id))
            landing = Position(action['x'], action['y'])
            ally_before = ally.position, ally.current_hp
            explicit = world.payload_positions(action, 'path')
            path = ([source.position, *explicit] if explicit else world.find_path(
                source, landing, max_distance=source.remaining_normal_move_distance(world), use_movement_cost=True))
            self.play(world, action)
            self.assertEqual((source.position, source.normal_move_actions_used, source.normal_move_steps_used),
                             (landing, 1, len(path) - 1))
            self.assertEqual((len(world.unit_cells(source)), (ally.position, ally.current_hp)), (4, ally_before))
            return source, path

        def kill_after_move(world, action):
            source, path = settle_move(world, action)
            swept = {cell for step in path[1:-1] for cell in source.footprint_cells_at(step)}
            self.assertTrue(swept.intersection(barrier | {blocker.position}))
            self.assertTrue(all(cell.x > 6 for cell in world.unit_cells(source)))
            self.play(world, attack)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((source.attacks_used, source.current_mana), (1, 0))
            return dict(path=[step.to_dict() for step in path], landing=source.position.to_dict(),
                        attack=attack, defeated=victim.unit_id)

        manual_result = kill_after_move(board, manual)
        trial = self.restore()
        source = trial.get_unit(dragon.unit_id)
        before = source.position, source.current_hp, source.current_mana, source.normal_move_actions_used
        rng = random.getstate(), trial.chess_rng.getstate()
        packets = []
        with prediction_observer(packets.append):
            selected, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
        self.assertEqual((random.getstate(), trial.chess_rng.getstate()), rng)
        self.assertEqual((source.position, source.current_hp, source.current_mana, source.normal_move_actions_used), before)
        shortlist, = [row for packet in packets for row in packet.get('move_shortlists', [])
                      if row['actor'] == dragon.unit_id]
        scored = [row for packet in packets for row in packet['candidates'] if row['actor'] == dragon.unit_id][-1]
        evidence = dict(actual_units=len(trial.all_units()), legal=legal, shortlist=shortlist,
                        standard_candidate_moves=scored['moves'], standard_choice=selected,
                        manual=manual, manual_result=manual_result, prediction_preserves_rng_and_actor=True)
        self.evidence(**evidence)
        self.assertEqual(positions(shortlist['legal']), positions(legal))
        detailed = positions(shortlist['detailed'])
        self.assertEqual(detailed, positions([row['payload'] for row in scored['moves']]))
        self.assertEqual(len(detailed), len(shortlist['detailed']))
        self.assertLessEqual(len(detailed), 8)
        self.assertTrue(detailed < positions(legal))
        self.assertIsNotNone(shortlist['offense'])
        self.assertIsNotNone(shortlist['retreat'])
        self.assertNotEqual(shortlist['offense'], shortlist['retreat'])
        self.assertTrue(positions([shortlist['offense'], shortlist['retreat']]) <= detailed)
        offense, retreat = move(shortlist['offense']), move(shortlist['retreat'])
        evidence['offense_result'] = kill_after_move(self.restore(), offense)
        self.assertIsNotNone(selected)
        evidence['standard_result'] = kill_after_move(trial, selected)

        def enemy_response(opening, *, safe):
            world = self.restore()
            source, _ = settle_move(world, opening)
            landing = source.position.to_dict()
            attacker = world.get_unit(victim.unit_id)
            self.advance(world, attacker)
            reply = self.strike(attacker, source)
            hp = source.current_hp
            if safe:
                self.play(world, dict(type='move', unit_id=attacker.unit_id, x=10, y=5))
                with self.assertRaises(core.ActionError):
                    world.perform_action(reply)
                self.assertEqual((source.current_hp, attacker.attacks_used), (hp, 0))
            else:
                self.play(world, reply)
                self.assertEqual(attacker.attacks_used, 1)
                self.assertLess(source.current_hp, hp)
            return dict(landing=landing, attack=reply, enemy_attacks_used=attacker.attacks_used,
                        enemy_position=attacker.position.to_dict(), actual_damage=hp - source.current_hp,
                        survived=source.alive)

        evidence['offense_counterattack'] = enemy_response(offense, safe=False)
        evidence['retreat_counterattack'] = enemy_response(retreat, safe=True)
        outside = next(cell for cell in legal if Position(cell['x'], cell['y']) not in detailed)
        outside_source, _ = settle_move(self.restore(), move(outside))
        evidence['outside_shortlist_formally_legal'] = outside_source.position.to_dict()
        self.evidence(**evidence)

    def standard_uses_real_side_wide_sword_grant_for_zero_magic_double_kill(self):
        dragon = create_hero('excel_r216', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        first, second, third, fourth, spare, reserve = [create_hero('bard', 2) for _ in range(6)]
        pieces = [(dragon, 5, 5), (first, 7, 5), (second, 8, 5), (third, 7, 7), (fourth, 9, 7),
                  (spare, 5, 11), (reserve, 15, 13), *((ally, 11 + index, 10) for index, ally in enumerate(swords))]
        board = self.frosted_board(pieces, (dragon, first, second, third, fourth, spare, reserve, *swords))
        for victim in (first, second, third, fourth):
            victim.current_hp = 0.5 if victim in (first, second) else 8
            victim.max_health, victim.current_mana, victim.base_stats.speed = 8, 0, 4
            victim.base_stats.defense = 3 if victim in (first, second) else 4
            victim.physical_immunity = True
        spare.current_mana, spare.current_hp, spare.max_health = 2, 8, 8
        dragon.current_mana = 0
        preempt = self.skill(dragon, 'ice_thorn', cells=[dict(x=5, y=y) for y in range(7, 13)])
        self.assertEqual(board.build_queued_action(preempt).target_unit_ids, [spare.unit_id])
        self.play(board, preempt)
        self.assertEqual((spare.current_mana, dragon.get_skill('ice_thorn').cooldown_remaining), (0, 3))

        grant = 'chess_synergy_pierce'
        self.assertEqual(dragon.role, '法师')
        self.assertTrue(all(ally.role == '剑士' for ally in swords))
        self.assertNotIn(grant, dragon.skill_map())
        self.assertNotIn('pierce', dragon.skill_map())
        team = [dragon, *swords]
        catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute) for unit in team}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in team]

        def sword_tier(group):
            return next(row for row in synergy_counts(group, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, enabled = sword_tier(roster[:-1]), sword_tier(roster)
        self.assertEqual((below['count'], below['tier'], enabled['count'], enabled['tier']), (2, 0, 3, 1))
        bond = SynergyField({1: [enabled]})
        board.add_field_effect(bond)
        bond.apply_initial(board)
        self.assertIn(grant, dragon.skill_map())
        self.assertNotIn(grant, first.skill_map())
        self.assertNotIn('pierce', dragon.skill_map())
        cast = self.skill(dragon, grant, cells=[first.position.to_dict(), second.position.to_dict()])
        alternate = self.gale_cast(dragon, True)
        spare_cast = self.skill(dragon, grant, cells=[dict(x=x, y=7) for x in (6, 7)])
        self.assertEqual(dragon.get_skill(grant).mana_cost_for_payload(board, dragon, cast), 0)
        self.assertCountEqual(board.build_queued_action(cast).target_unit_ids, [first.unit_id, second.unit_id])
        self.assertCountEqual(board.build_queued_action(alternate).target_unit_ids,
                              [unit.unit_id for unit in (first, second, third, fourth)])
        self.save_board(board, dragon, '白玉龙仍是零魔法师，另外三名真剑士才激活全队穿刺。免费狂风实际弱化四敌，免费穿刺直接击杀两名半血物免。')

        gale = self.restore()
        self.play(gale, alternate)
        self.assertEqual([gale.get_unit(unit.unit_id).current_hp for unit in (first, second, third, fourth)], [0.5, 0.5, 8, 8])
        self.assertEqual([self.gale_layers(gale.get_unit(unit.unit_id)) for unit in (first, second, third, fourth)], [1] * 4)

        def finish(world, action):
            source = world.get_unit(dragon.unit_id)
            self.assertEqual(action.get('skill_code'), grant)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(grant).uses_this_turn), (0, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(spare_cast)
            later_victim = world.get_unit(third.unit_id)
            self.assertEqual(later_victim.current_hp, 8)
            self.advance(world, source)
            self.play(world, spare_cast)
            self.assertEqual((source.current_mana, later_victim.current_hp, source.get_skill(grant).uses_this_turn),
                             (0, 7.75, 1))
            return dict(actual_kills=2, mana_fee=0, free_pool_used=1, repeat_without_fee_refused=True,
                        next_owner_round_actual_hit=0.25)

        self.compare_active(board, dragon, cast, finish, actual_sword_tier=enabled, actual_four_unit_gale=alternate,
                            four_wind_layers_and_no_kill=True)
