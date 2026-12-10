"""R213 real rider-and-ship Standard choices from signed thirty-unit boards."""

import random
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.heroes.red_dragon import RedDragonAreaAttack
from wujiang.tactical.heroes.mechanics.water_weather import WaterWeatherField
from wujiang.tactical.heroes.yasha_ship import YashaShipAreaAttack
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YashaNativeChoices(LucunChoices):
    def yasha_board(self, pieces, order, *, total=30):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        remaining = total - len(board.all_units())
        for index in range(remaining):
            board.add_unit(create_hero('bard', 1), Position(index % 16, 14 + index // 16))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.settle(board)
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), total)
        mounted = board.mounted_unit_for(order[0])
        self.assertIsNotNone(mounted)
        self.assertIn(mounted, board.current_turn_bundle_units())
        self.assertEqual(len(board.unit_cells(mounted)), 4)
        return board, mounted

    @staticmethod
    def cannon(ship, x, y):
        return dict(type='attack', unit_id=ship.unit_id, cells=[dict(x=x, y=y)])

    def rush(self, ship, x, y):
        return self.skill(ship, 'yasha_ship_rush', x=x, y=y)

    def cannon_targets(self, board, action):
        try:
            return set(board.build_queued_action(action).target_unit_ids)
        except core.ActionError:
            return set()

    def standard_rush_opens_two_real_cannon_kills_instead_of_approaching_immune_decoy(self):
        rider = create_hero('excel_r213', 1)
        decoy, south_left, south_right, reserve = [create_hero('bard', 2) for _ in range(4)]
        board, ship = self.yasha_board([(rider, 4, 4), (decoy, 10, 4), (south_left, 8, 12),
                                        (south_right, 9, 12), (reserve, 15, 10)],
                                       (rider, decoy, south_left, south_right, reserve))
        decoy.current_hp, decoy.current_mana, decoy.physical_immunity = 1, 0, True
        for foe in (south_left, south_right):
            foe.current_hp, foe.base_stats.defense, foe.current_mana = 0.5, 5, 0
        board.blocked_cells.add((4, 11))
        south, east = self.rush(ship, 4, 11), self.rush(ship, 10, 4)
        south_shot, east_shot = self.cannon(ship, 8, 11), self.cannon(ship, 10, 4)
        route_skill = ship.get_skill('yasha_ship_rush')
        self.assertEqual(route_skill.route(board, ship, Position(4, 11))[-1], Position(4, 9))
        self.assertEqual(route_skill.route(board, ship, Position(10, 4))[-1], Position(8, 4))
        targets = {south_left.unit_id, south_right.unit_id}
        self.assertFalse(self.cannon_targets(board, south_shot) & targets)
        self.assertEqual((ship.attacks_used, ship.normal_move_actions_used), (0, 0))
        self.save_board(board, ship, '整套标准可自由选夜叉或其船。南驶至地形旁后炮击真实击杀两敌，东侧醒目近敌物免。')

        def finish(world, opening):
            boat, source = (world.get_unit(unit.unit_id) for unit in (ship, rider))
            self.play(world, opening)
            followup = None
            if world.unit_belongs_to_current_turn(boat) and boat.attacks_used < boat.attack_actions_per_turn():
                if targets <= self.cannon_targets(world, south_shot):
                    followup = south_shot
                elif decoy.unit_id in self.cannon_targets(world, east_shot):
                    followup = east_shot
                if followup is not None:
                    self.play(world, followup)
            self.assertIs(world.mounted_unit_for(source), boat)
            self.assertEqual(source.position, boat.position)
            return dict(south_kills=sorted(targets - world.units.keys()), decoy_hp=world.get_unit(decoy.unit_id).current_hp,
                        ship_anchor=boat.position.to_dict(), rider_anchor=source.position.to_dict(),
                        ship_attack_spent=boat.attacks_used, ship_ordinary_move_spent=boat.normal_move_actions_used,
                        rider_ordinary_move_spent=source.normal_move_actions_used, actual_followup=followup)

        foil = finish(self.restore(), east)
        self.assertEqual((foil['south_kills'], foil['decoy_hp'], foil['actual_followup']), ([], 1, east_shot))
        expected = finish(board, south)
        self.assertEqual((expected['south_kills'], expected['actual_followup'], expected['ship_attack_spent'],
                          expected['ship_ordinary_move_spent'], expected['rider_ordinary_move_spent']),
                         (sorted(targets), south_shot, 1, 0, 0))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(ship.unit_id))
        self.evidence(manual=south, manual_result=expected, legal_east=east, real_east_result=foil,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=south, manual_result=expected, legal_east=east, real_east_result=foil,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual((choice.get('skill_code'), actual['south_kills'], actual['ship_ordinary_move_spent']),
                         ('yasha_ship_rush', sorted(targets), 0))

    def sea_cannon_board(self):
        rider, ally = [create_hero(code, 1) for code in ('excel_r213', 'bard')]
        east, middle, far_edge, west, reserve = [create_hero('bard', 2) for _ in range(5)]
        board, ship = self.yasha_board([(rider, 4, 4), (ally, 9, 4), (east, 8, 4), (middle, 9, 5),
                                        (far_edge, 10, 6), (west, 2, 8), (reserve, 14, 10)],
                                       (rider, east, middle, far_edge, west, reserve, ally))
        for enemy in (east, middle, far_edge, west):
            enemy.current_hp, enemy.base_stats.defense, enemy.current_mana = 0.5, 4, 0
        ally.current_hp, ally.current_mana = 0.5, 0
        east.shields = far_edge.shields = 1
        board.add_field_effect(WaterWeatherField('大海', list(board.unit_cells(ship)), duration=5), source=rider)
        return board, ship, ally, east, middle, far_edge, west

    def standard_sea_cannon_uses_real_half_pierce_and_three_by_three_instead_of_rushing_past(self):
        board, ship, ally, east, middle, far_edge, west = self.sea_cannon_board()
        self.assertEqual(ship.stat('speed'), 7)
        self.assertTrue(ship.get_skill('yasha_ship_rush').can_use(board, ship)[0])
        shot = self.cannon(ship, 8, 4)
        west_shot = self.cannon(ship, 1, 7)
        targets = {east.unit_id, middle.unit_id, far_edge.unit_id}
        self.save_board(board, ship, '目标三敌分布只有海中3×3同时命中。区内伙伴不受炮击，西区仅一敌。',
                        pressure_scope='sea_ship_full')

        def finish(world, shot_action):
            boat = world.get_unit(ship.unit_id)
            packet = world.build_queued_action(shot_action)
            self.assertEqual((shot_action.get('type'), packet.actor_id), ('attack', boat.unit_id))
            self.play(world, shot_action)
            return dict(three_foes_killed=sorted(targets - world.units.keys()), west_killed=west.unit_id not in world.units,
                        friend_hp=world.get_unit(ally.unit_id).current_hp, actual_receivers=sorted(packet.target_unit_ids),
                        cells_hit=len(packet.target_cells), half_pierce=bool(packet.payload.get('half_ignore_shield')),
                        attack_spent=boat.attacks_used, rush_spent=boat.get_skill('yasha_ship_rush').uses_this_turn)

        west_only = finish(self.restore(), west_shot)
        self.assertEqual((west_only['three_foes_killed'], west_only['west_killed'], west_only['cells_hit']), ([], True, 9))
        land = self.restore()
        sea = next(effect for effect in land.field_effects if getattr(effect, 'weather_name', '') == '大海')
        land.remove_field_effect(sea)
        self.assertEqual(land.get_unit(ship.unit_id).stat('speed'), 3)
        land_result = finish(land, shot)
        self.assertEqual((land_result['three_foes_killed'], land_result['half_pierce'], land_result['cells_hit']),
                         ([middle.unit_id], False, 4))
        self.assertEqual((land.get_unit(east.unit_id).current_hp, land.get_unit(east.unit_id).total_shields()), (0.5, 0))
        expected = finish(board, shot)
        self.assertEqual(expected, dict(three_foes_killed=sorted(targets), west_killed=False, friend_hp=0.5,
                                        actual_receivers=sorted(targets), cells_hit=9, half_pierce=True,
                                        attack_spent=1, rush_spent=0))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(ship.unit_id))
        self.evidence(manual=shot, manual_result=expected, actual_alternative_sea=west_only, actual_land=land_result,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=shot, manual_result=expected, actual_alternative_sea=west_only, actual_land=land_result,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

    def geometry_reuse_keeps_all_standard_candidates_scores_and_order(self):
        board, ship, _, _, _, _, _ = self.sea_cannon_board()
        self.save_board(board, ship, '同一真实海上炮击局，比较旧逐格扫描几何和优化后的全部有序正式候选。')

        def previous_patterns(component, world, actor):
            if actor.position is None:
                return []
            size = 3 if world.unit_in_weather('大海', actor) else 2
            body = set(world.unit_cells(actor))
            patterns = []
            for y in range(world.height - size + 1):
                for x in range(world.width - size + 1):
                    cells = [Position(x + dx, y + dy) for dy in range(size) for dx in range(size)]
                    if not body.intersection(cells) and any(world.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                                                             for cell in cells):
                        patterns.append((Position(x, y), cells))
            return patterns

        def observe(world):
            start = random.getstate(), world.chess_rng.getstate()
            output = []
            with prediction_observer(output.append):
                choice, actor = ai.choose_turn_bundle_action(world, list(world.current_turn_bundle_units()), 'standard')
            self.assertEqual((random.getstate(), world.chess_rng.getstate()), start)
            rows = [item for batch in output for item in batch['candidates']]
            self.assertTrue(rows)
            return choice, actor.unit_id, rows

        with (patch.object(YashaShipAreaAttack, 'patterns', previous_patterns),
              patch.object(YashaShipAreaAttack, 'area', RedDragonAreaAttack.area)):
            reference = observe(self.restore())
        optimized = observe(self.restore())
        self.evidence(reference=reference, optimized=optimized,
                      candidate_batches=len(optimized[2]),
                      ordered_candidate_rows=sum(len(item['actions']) for item in optimized[2]))
        self.assertEqual(optimized, reference)
        self.assertEqual((optimized[0]['type'], optimized[1]), ('attack', ship.unit_id))

    def isolated_cannon_candidate_scoring_selects_and_settles_real_sea_hit(self):
        board, ship, ally, east, middle, far_edge, west = self.sea_cannon_board()
        self.save_board(board, ship, '仅测原有标准AI在正式大海炮击窗口的候选与评分，并实际结算最优炮击。')
        profile = ai.difficulty_profile('standard')

        def measure():
            trial = self.restore()
            boat = trial.get_unit(ship.unit_id)
            initial_rng = random.getstate(), trial.chess_rng.getstate()
            wall, cpu = perf_counter(), process_time()
            attack = next(action for action in trial.action_snapshot_for(boat)['actions'] if action['kind'] == 'attack')
            candidates = ai.build_attack_candidates(trial, boat, attack, profile)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((random.getstate(), trial.chess_rng.getstate()), initial_rng)
            return candidates, elapsed

        candidates, elapsed = measure()
        timings = [elapsed]
        if elapsed[0] > 200:
            for _ in range(2):
                repeated, sample = measure()
                self.assertEqual(repeated, candidates)
                timings.append(sample)
        with patch.object(type(ship), 'ai_policy', None):
            original_candidates, control_ms = measure()
        self.assertEqual(candidates, original_candidates)
        self.assertTrue(candidates)
        best = max(candidates, key=lambda candidate: candidate.score)
        affected = [east.unit_id, middle.unit_id, far_edge.unit_id]
        self.assertCountEqual(board.build_queued_action(best.payload).target_unit_ids, affected)
        self.play(board, best.payload)
        self.assertTrue(all(unit_id not in board.units for unit_id in affected))
        self.assertEqual((ally.current_hp, west.current_hp, ship.attacks_used), (0.5, 0.5, 1))
        self.evidence(standard=best.payload, candidate_count=len(candidates), actual_foes_destroyed=affected,
                      friendly_hp=ally.current_hp, same_order_and_scores_without_move_policy=True,
                      retained_candidates=[dict(payload=row.payload, score=row.score) for row in candidates],
                      isolated_policy_control_wall_cpu_ms=control_ms[0])
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
            verified_components=['YashaShipAreaAttack'], candidates=len(candidates),
            samples_wall_cpu_ms=timings, choice=best.payload,
            selection='完整标准AI炮击候选生成与评分，最高分通过正式结算。',
        ))

    def standard_rebuild_after_real_loss_uses_footprint_that_can_fire_on_two_enemies(self):
        rider = create_hero('excel_r213', 1)
        shooter, east_first, east_second, reserve = [create_hero(code, 2) for code in
                                                    ('bard', 'elite_soldier', 'elite_soldier', 'bard')]
        board, original = self.yasha_board([(rider, 5, 5), (shooter, 1, 5), (east_first, 11, 4),
                                            (east_second, 11, 5), (reserve, 14, 9)],
                                           (rider, shooter, east_first, east_second, reserve), total=31)
        original.current_hp = 0.5
        shooter.current_mana, shooter.base_stats.attack, shooter.physical_immunity = 0, 8, True
        for enemy in (east_first, east_second):
            enemy.current_hp, enemy.base_stats.defense, enemy.current_mana = 0.5, 5, 0
        self.advance(board, shooter)
        old_hp = rider.current_hp
        self.play(board, self.strike(shooter, rider))
        self.assertNotIn(original.unit_id, board.units)
        self.assertEqual(rider.current_hp, old_hp)
        self.assertIsNone(board.mounted_unit_for(rider))
        self.assertTrue(rider.has_status('四脚巨船重召冷却'))
        self.advance(board, rider)
        code = 'yasha_four_leg_ship'
        rebuild = rider.get_skill(code)
        self.assertFalse(rebuild.can_use(board, rider)[0])
        self.advance(board, rider)
        self.assertTrue(rebuild.can_use(board, rider)[0])
        self.assertEqual(len(board.all_units()), 30)
        east, west = self.skill(rider, code, x=5, y=4), self.skill(rider, code, x=4, y=4)
        self.assertTrue(rebuild.can_use(board, rider, east)[0])
        self.assertTrue(rebuild.can_use(board, rider, west)[0])
        victims = {east_first.unit_id, east_second.unit_id}
        self.save_board(board, rider, '敌方正式攻击骑手实际击毁坐骑，完整冷却后两落点均合法。东向新船等真实下一轮后能炮击两敌，西向只靠近物免诱饵。')

        def finish(world, action):
            source = world.get_unit(rider.unit_id)
            mana_before = source.current_mana
            self.play(world, action)
            boat = world.mounted_unit_for(source)
            if boat is None:
                return dict(rebuilt=False, killed=[])
            self.assertNotEqual(boat.unit_id, original.unit_id)
            self.assertEqual((boat.summoner_id, boat.mount_owner_id), (source.unit_id, source.unit_id))
            self.assertIn(source.position, world.unit_cells(boat))
            self.assertEqual(len(world.unit_cells(boat)), 4)
            self.assertEqual(source.current_mana, mana_before)
            self.assertFalse(boat.turn_ready)
            self.assertFalse(boat.can_take_turn_actions(world))
            self.assertFalse(source.get_skill(code).can_use(world, source)[0])
            self.advance(world, source)
            self.assertIn(boat, world.current_turn_bundle_units())
            self.assertTrue(boat.can_take_turn_actions(world))
            fire = self.cannon(boat, 10, 4)
            can_fire = victims <= self.cannon_targets(world, fire)
            if can_fire:
                self.play(world, fire)
            return dict(rebuilt=True, anchor=boat.position.to_dict(), killed=sorted(victims - world.units.keys()),
                        cannon_after_reentry=can_fire, formal_followup=fire if can_fire else None,
                        first_board_units=30, ordinary_summon_waited=True, rider_fee=0)

        west_result = finish(self.restore(), west)
        self.assertEqual((west_result['rebuilt'], west_result['killed'], west_result['cannon_after_reentry']),
                         (True, [], False))
        expected = finish(board, east)
        self.assertEqual((expected['rebuilt'], expected['killed'], expected['cannon_after_reentry']),
                         (True, sorted(victims), True))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(rider.unit_id))
        self.evidence(manual=east, manual_result=expected, other_legal_anchor=west, west_result=west_result,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=east, manual_result=expected, other_legal_anchor=west, west_result=west_result,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual((choice.get('skill_code'), actual['rebuilt'], actual['killed']),
                         (code, True, sorted(victims)))

    def normal_move_shortlist_preserves_cannon_and_retreat_with_all_legal_moves_recorded(self):
        rider = create_hero('excel_r213', 1)
        east, other, reserve = (create_hero('bard', 2) for _ in range(3))
        board, ship = self.yasha_board([(rider, 4, 5), (east, 12, 4), (other, 12, 5), (reserve, 15, 10)],
                                       (rider, east, other, reserve))
        rider.current_mana = 0
        for foe in (east, other):
            foe.current_hp, foe.current_mana, foe.base_stats.defense = 0.5, 0, 5
        east.base_stats.attack, east.base_stats.attack_range = 7, 5
        east.base_stats.speed = 2
        ship.current_hp = ship.max_health = 8
        rush = ship.get_skill('yasha_ship_rush')
        rush.sync_turn_scope(board)
        rush.uses_this_turn = rush.max_uses_per_turn
        shot = self.cannon(ship, 11, 4)
        prey = {east.unit_id, other.unit_id}
        self.assertFalse(self.cannon_targets(board, shot) & prey)
        move_entry = next(entry for entry in board.action_snapshot_for(ship)['actions'] if entry['kind'] == 'move')

        def move(cell):
            return {'type': 'move', 'unit_id': ship.unit_id, **cell}

        def keys(cells):
            return {(cell['x'], cell['y']) for cell in cells}

        legal = [cell for cell in move_entry['preview']['cells'] if ai.payload_is_legal(board, move(cell))]
        self.assertGreater(len(legal), 8)
        self.save_board(board, ship, '整船普通走位；东侧能打开真实双击破炮击，西侧仍有敌方真实威胁之外的撤退落点。')
        trace = {}
        for mode in ('original', 'shortlist'):
            trial = self.restore()
            packets = []
            with (patch.object(type(ship), 'ai_policy', None if mode == 'original' else ship.ai_policy),
                  prediction_observer(packets.append)):
                choice, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
            observed = [row for packet in packets for row in packet['candidates'] if row['actor'] == ship.unit_id][-1]
            trace[mode] = dict(choice=choice, detailed=[row['payload'] for row in observed['moves']],
                               shortlist=[row for packet in packets for row in packet.get('move_shortlists', [])
                                          if row['actor'] == ship.unit_id])
        self.evidence(legal=legal, trace=trace)
        verified, = trace['shortlist']['shortlist']
        self.assertEqual(keys(trace['original']['detailed']), keys(legal))
        self.assertEqual(keys(verified['legal']), keys(legal))
        self.assertEqual(keys(verified['detailed']), keys(trace['shortlist']['detailed']))
        self.assertLessEqual(len(verified['detailed']), 8)
        self.assertTrue(keys([verified['offense'], verified['retreat']]) <= keys(verified['detailed']))
        self.assertNotEqual(verified['offense'], verified['retreat'])

        def settle_move(world, action):
            self.assertEqual((action.get('type'), action.get('unit_id')), ('move', ship.unit_id))
            boat, source = (world.get_unit(unit.unit_id) for unit in (ship, rider))
            self.play(world, action)
            self.assertEqual((boat.position, source.position), (Position(action['x'], action['y']), boat.position))
            self.assertEqual((boat.normal_move_actions_used, source.normal_move_actions_used), (1, 0))
            return boat

        def fire(world, action):
            boat = settle_move(world, action)
            targets = self.cannon_targets(world, shot)
            self.assertTrue(prey <= targets)
            self.play(world, shot)
            killed = sorted(prey - world.units.keys())
            self.assertCountEqual(killed, prey)
            return dict(anchor=boat.position.to_dict(), actual_cannon=shot, defeated=killed)

        def enemy_counter(action, in_range):
            world = self.restore()
            boat = settle_move(world, action)
            threat = world.get_unit(east.unit_id)
            self.advance(world, threat)
            self.play(world, {'type': 'move', 'unit_id': threat.unit_id, 'x': 11, 'y': 2})
            attack = dict(type='attack', unit_id=threat.unit_id, target_unit_id=boat.unit_id)
            before = boat.current_hp
            if in_range:
                self.play(world, attack)
                self.assertLess(boat.current_hp, before)
            else:
                with self.assertRaises(core.ActionError):
                    world.perform_action(attack)
                self.assertEqual(boat.current_hp, before)
            return dict(anchor=boat.position.to_dict(), hp_loss=before - boat.current_hp)

        manual_offense = fire(self.restore(), move(verified['offense']))
        exposed = enemy_counter(move(verified['offense']), True)
        safe = enemy_counter(move(verified['retreat']), False)
        official = {mode: fire(self.restore(), record['choice']) for mode, record in trace.items()}
        self.evidence(legal=legal, trace=trace, manual_offense=manual_offense,
                      enemy_from_offense=exposed, enemy_from_retreat=safe, official=official)
