"""R211 real local/global weather damage and tier-two Warlock death effect."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_sun_wheel_defenses import SunWheelDefenses
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.golden_wheel_lucun import WheelBurnArea, WheelSunlight
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class SunWheelWeatherBond(SunWheelDefenses):
    def padded(self, pieces, order, starting_units):
        occupied = {cell for _, cell in pieces}
        background = [(x, y) for y in (16, 17) for x in range(18) if (x, y) not in occupied]
        count = starting_units - len(pieces)
        self.assertGreaterEqual(len(background), count)
        pieces = [*pieces, *((create_hero('bard', 1 + index % 2), cell)
                             for index, cell in enumerate(background[:count]))]
        board = self.arena(pieces, order)
        self.assertEqual(len(board.all_units()), starting_units)
        return board

    def time_production_action(self, board, choice, component, selection):
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        wall, cpu = perf_counter(), process_time()
        self.play(board, choice)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=actual_units, after_units=len(board.all_units()),
            seed=self.audit_spec['seed'], candidates=1, choice=choice, samples_wall_cpu_ms=[elapsed],
            verified_components=[component], selection=selection,
        ))

    def real_sunny_weather_local_boundary_fire_water_attacks_skills_and_same_name_no_stack(self):
        records = []
        for code, element, ideal in (('fire_funeral', '火', 0.5), ('excel_r040', '水', 0.125)):
            for mode in ('absent', 'local_inside', 'local_outside', 'overlap'):
                owner, weather_maker, attacker, target = (create_hero(key, side) for key, side in (
                    ('excel_r211', 1), ('excel_r173', 1), (code, 1), ('bard', 2)))
                x, target_x, end_x = (15, 14, 13) if mode == 'local_outside' else (14, 15, 16)
                board = self.padded([(owner, (5, 8)), (weather_maker, (15, 12)),
                                     (attacker, (x, 4)), (target, (target_x, 4))],
                                    (owner, weather_maker, attacker, target),
                                    30 if mode == 'absent' else 29)
                starting_speed = 2 if mode == 'overlap' else 3
                attacker.base_stats.attack, attacker.base_stats.speed, attacker.current_mana = 4, starting_speed, 2
                target.base_stats.defense, target.base_stats.speed, target.current_mana = 5, 1, 0
                target.current_hp = target.max_health = 8
                if mode != 'absent':
                    wheel = self.summon(board, owner, Position(6, 7))
                    local, = [effect for effect in board.field_effects if isinstance(effect, WheelSunlight)]
                    self.assertEqual((wheel.position.offset(1, 1), len(local.affected_cells(board))),
                                     (Position(7, 8), 225))
                    self.assertEqual(board.weather_effect_applies(local, attacker), mode != 'local_outside')
                    self.assertEqual(board.weather_effect_applies(local, target), mode == 'local_outside')
                self.assertEqual(len(board.all_units()), 30)
                self.advance(board, weather_maker)
                if mode == 'overlap':
                    self.play(board, self.skill(weather_maker, 'sky_fire'))
                    sunny = [effect for effect in board.field_effects if getattr(effect, 'weather_name', '') == '烈日']
                    self.assertEqual(len(sunny), 2)
                    self.assertEqual(sum(board.weather_effect_applies(effect, attacker) for effect in sunny), 1)
                self.advance(board, attacker)
                inside = mode in {'local_inside', 'overlap'}
                self.assertEqual((attacker.attribute, attacker.stat('attack'), attacker.stat('speed'),
                                  target.stat('speed')), (element, 4, starting_speed - int(inside), 1))
                self.play(board, self.strike(attacker, target))
                first = 8 - target.current_hp
                pierce = self.skill(attacker, 'pierce', cells=[
                    {'x': target_x, 'y': 4}, {'x': end_x, 'y': 4}])
                if code == 'fire_funeral' and mode == 'local_inside':
                    self.time_production_action(board, pierce, 'WheelSunlight',
                                                '真实日轮烈日边界内火葬者向外穿刺，守5受体实际损血0.5')
                else:
                    self.play(board, pierce)
                second = 8 - first - target.current_hp
                want = ideal if inside else 0.25
                self.assertEqual((first, second, attacker.current_mana), (want, want, 0.5))
                speed_before_move = attacker.stat('speed')
                if mode == 'local_inside':
                    self.play(board, dict(type='move', unit_id=attacker.unit_id, x=15, y=3))
                    self.assertEqual(attacker.position, Position(15, 3))
                    self.assertFalse(board.weather_effect_applies(local, attacker))
                    self.assertEqual(attacker.stat('speed'), 3)
                records.append(dict(element=element, mode=mode, attacker_speed=attacker.stat('speed'),
                                    attacker_x=x, target_x=target_x, basic_hp_loss=first,
                                    skill_hp_loss=second, target_speed_floor=target.stat('speed'),
                                    speed_before_move=speed_before_move,
                                    true_move_outside_restores_speed=mode == 'local_inside'))
        self.evidence(modes=records, exact_225_cells=True, same_named_global_and_local_count_once=True)

    def physical_wheel_destruction_clears_weather_and_only_warlock_tier_two_explodes(self):
        records = []
        for active in (False, True):
            owner, killer, near, far = (create_hero(code, side) for code, side in (
                ('excel_r211', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
            warlocks = [create_hero(f'excel_r{n:03d}', 1) for n in (62, 92, 125, 133, 205)]
            guests = [(member, position) for member, position in zip(
                warlocks, ((12, 12), (15, 12), (12, 15), (15, 15), (15, 3)))]
            board = self.padded([(owner, (6, 8)), (killer, (10, 8)), (near, (6, 7)),
                                 (far, (12, 7)), *guests], (owner, killer), 27 if active else 29)
            owner.current_hp = owner.max_health = 8
            for unit in (killer, near, far):
                unit.current_hp = unit.max_health = 8
                unit.current_mana = 0
            killer.base_stats.attack = 8
            owner.current_mana = 0
            team = [owner, *warlocks]
            self.assertTrue(all(unit.role == '术士' for unit in team))
            catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                       for unit in team}
            members = [SimpleNamespace(code=unit.hero_code) for unit in team]

            def warlock_entry(lineup):
                return next(row for row in synergy_counts(lineup, catalog)
                            if (row['category'], row['name']) == ('role', '术士'))

            prior, entry = warlock_entry(members[:-1]), warlock_entry(members)
            self.assertEqual((prior['count'], prior['tier'], entry['count'], entry['tier']), (5, 1, 6, 2))
            if active:
                field = SynergyField({1: [entry]})
                board.add_field_effect(field)
                wheel_body = {(x, y) for x in (7, 8, 9) for y in (7, 8, 9)}
                # Reserve the intended footprint only for the opening-demon
                # placement. Remove every reservation before Sun Wheel declares.
                self.assertFalse(board.blocked_cells.intersection(wheel_body))
                board.blocked_cells.update(wheel_body)
                field.apply_initial(board)
                board.blocked_cells.difference_update(wheel_body)
            self.assertEqual(len(board.all_units()), 29)
            wheel = self.summon(board, owner, Position(7, 7))
            self.assertEqual(len(board.all_units()), 30)
            weather, = [effect for effect in board.field_effects if isinstance(effect, WheelSunlight)]
            self.assertEqual((len(board.unit_cells(wheel)), wheel.stat('attack'), wheel.stat('defense'),
                              wheel.stat('speed'), wheel.targeting_range()), (9, 0, 7, 0, 7))
            wheel.current_hp = 0.75
            self.advance(board, owner)
            burn_cells = [Position(x, y) for x in range(2, 6) for y in range(2, 6)]
            self.assertFalse(board.effect_units_at_cells(burn_cells))
            self.play(board, self.skill(wheel, 'sun_wheel_blast', cells=[cell.to_dict() for cell in burn_cells]))
            burn, = [effect for effect in board.field_effects if isinstance(effect, WheelBurnArea)]
            self.assertEqual(set(burn.affected_cells(board)), set(burn_cells))
            self.advance(board, killer)
            before_hp = killer.current_hp, near.current_hp, far.current_hp, owner.current_hp
            self.assertEqual(before_hp, (8, 8, 8, 8))
            attack = self.strike(killer, wheel)
            self.assertEqual(board.build_queued_action(attack).target_unit_ids, [wheel.unit_id])
            if active:
                self.time_production_action(board, attack, 'WarlockSynergy',
                                            '实际普攻击破日轮，六术士羁绊对周围敌人按攻3结算')
            else:
                self.play(board, attack)
            self.assertNotIn(wheel.unit_id, board.units)
            self.assertIn(wheel, board.destroyed_units)
            self.assertNotIn(weather, board.field_effects)
            self.assertNotIn(burn, board.field_effects)
            self.assertFalse(board.unit_in_weather('烈日', near))
            self.assertEqual((killer.current_hp, near.current_hp, far.current_hp, owner.current_hp),
                             (8, 8 - board.damage_rule.calculate_damage(3, near.stat('defense')) if active else 8, 8, 8))
            self.assertIsNone(board.winner)
            self.advance(board, owner)
            self.assertFalse(owner.get_skill('sun_wheel_summon').can_use(board, owner)[0])
            self.assertFalse(owner.get_skill('sun_wheel_festival').can_use(board, owner)[0])
            records.append(dict(tier=2 if active else 0, nearby_enemy_hp=near.current_hp,
                                distant_enemy_hp=far.current_hp, nearby_ally_hp=owner.current_hp,
                                wheel_removed_by_real_basic_attack=True, local_weather_removed=True,
                                real_burn_area_removed=True, no_resummon_or_festival=True,
                                count_before_destruction=30))
        self.evidence(branches=records, activated_from_six_real_warlocks=True)
