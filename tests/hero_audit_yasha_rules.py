"""Formal R213 cannon, water, and terrain controls."""

from pathlib import Path
from random import Random, seed
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait
from wujiang.tactical.heroes.common import PierceSkill, StealthSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yasha_ship import YashaFourLegShip
from wujiang.tactical.rooms.special_battle import BPSpecialModeEffect
from wujiang.tools.ai_stress import atomic_json


def cannon(ship, x, y):
    return dict(type='attack', unit_id=ship.unit_id, cells=[dict(x=x, y=y)])


class CannonWitness(Trait):
    def __init__(self):
        super().__init__('实际炮击记录', '')
        self.hits = []

    def on_after_damage(self, battle, context):
        if context.target is self.owner:
            self.hits.append(dict(attack=context.attack_power, defense=self.owner.stat('defense'),
                                  area_hits=context.area_cell_hits, raw=context.raw_damage,
                                  actual=context.actual_damage, shield_used=context.shield_consumed,
                                  half=context.half_ignore_shield, full=context.ignore_shield))


class YashaRules(MirrorCommonAudit):
    def board_with_ship(self, rider, locations, order, *, big_rock=False):
        seed(self.audit_spec['seed'])
        board = Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = Random(self.audit_spec['seed'])
        for piece, x, y in locations:
            if piece is rider:
                wall, cpu = perf_counter(), process_time()
            board.add_unit(piece, Position(x, y))
            if piece is rider:
                entrance_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
                self.assertIsNotNone(board.mounted_unit_for(rider))
        for index in range(29 - len(locations)):
            board.add_unit(create_hero('bard', 1), Position(1 + index % 13, 13 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        if big_rock:
            rule = BPSpecialModeEffect(['big_rock'])
            board.add_field_effect(rule)
            rule.initialize(board)
        board.start_battle()
        ship = board.mounted_unit_for(rider)
        self.assertIsNotNone(ship)
        self.assertEqual(len(board.all_units()), 30)
        self.assertIs(board.current_turn_unit(), order[0])
        return board, ship, entrance_ms

    @staticmethod
    def evidence(**fields):
        atomic_json(Path('outcome.json'), fields)

    def cannon_applies_actual_extra_coverage_to_one_enemy_recipient(self):
        rider, ally = create_hero('excel_r213', 1), create_hero('bard', 1)
        target = YashaFourLegShip(2)
        reserve = create_hero('bard', 2)
        target.base_stats.defense = 5
        target.max_health = target.current_hp = 10
        board, ship, _ = self.board_with_ship(rider, [(rider, 4, 4), (target, 8, 5),
                                                     (ally, 7, 4), (reserve, 13, 7)], (rider, reserve))
        self.save_board(board, rider, '陆地炮击。同一敌方2×2实体分别只覆盖一格与覆盖全身，验证单次结算的多格加成。')

        def fire(world, action, hits):
            victim = world.get_unit(target.unit_id)
            source = world.get_unit(ship.unit_id)
            friendly = world.get_unit(ally.unit_id)
            queued = world.build_queued_action(action)
            covered = world.payload_positions(queued.payload, 'attack_cells')
            self.assertEqual(len(covered), 4)
            self.assertEqual(world.unit_hit_count_for_cells(victim, covered), hits)
            self.assertEqual(queued.target_unit_ids, [target.unit_id])
            before = friendly.current_hp
            self.play(world, action)
            self.assertEqual((friendly.current_hp, source.attacks_used), (before, 1))
            return dict(hp=victim.current_hp, covered_body_cells=hits, actual_action=action)

        partial = fire(self.restore(), cannon(ship, 7, 4), 1)
        full = fire(board, cannon(ship, 8, 5), 4)
        self.evidence(partial=partial, full=full, friendly_unchanged=True)
        self.assertEqual((partial['hp'], full['hp']), (9.5, 9))

    def entering_leaving_real_sea_changes_paid_shield_result_and_attack_shape(self):
        rider, mage = create_hero('excel_r213', 1), create_hero('excel_r272', 1)
        land_target, sea_target, corner = [create_hero('bard', 2) for _ in range(3)]
        friendly = create_hero('bard', 1)
        locations = [(rider, 4, 5), (mage, 2, 5), (land_target, 7, 5), (sea_target, 8, 6),
                     (corner, 10, 7), (friendly, 9, 6)]
        board, ship, entrance_ms = self.board_with_ship(rider, locations, (rider, mage, land_target))
        self.assertEqual((rider.stat('attack'), rider.stat('defense'), rider.stat('speed'),
                          rider.targeting_range(), rider.current_mana), (4, 3, 3, 1, 4))
        for target in (land_target, sea_target, corner, friendly):
            target.current_hp = target.max_health = 8
            target.base_stats.defense = 5
        witness = CannonWitness()
        sea_target.traits.append(witness.bind(sea_target))
        land_target.shields = 1
        land = cannon(ship, 6, 4)
        self.assertEqual(ship.stat('speed'), 3)
        queued = board.build_queued_action(land)
        self.assertFalse(queued.payload.get('half_ignore_shield'))
        self.assertEqual(queued.target_unit_ids, [land_target.unit_id])
        self.play(board, land)
        self.assertEqual((land_target.current_hp, land_target.total_shields()), (8, 0))

        self.advance(board, mage)
        weather = self.skill(mage, 'water_home', cells=[dict(x=x, y=y) for x in range(2, 7) for y in range(3, 8)])
        self.play(board, weather)
        self.assertTrue(board.unit_in_weather('大海', ship))
        self.advance(board, rider)
        self.assertEqual((ship.stat('speed'), ship.stat('attack')), (7, 5))
        sea_target.shields = 1
        at_sea = cannon(ship, 8, 5)
        queued = board.build_queued_action(at_sea)
        self.assertTrue(queued.payload['half_ignore_shield'])
        self.assertEqual(len(queued.payload['attack_cells']), 9)
        self.assertCountEqual(queued.target_unit_ids, (sea_target.unit_id, corner.unit_id))
        self.save_board(board, rider, '正式家乡已生效，当前海上炮击有第三行目标和带盾受体。')
        wall, cpu = perf_counter(), process_time()
        self.play(board, at_sea)
        marine_ms = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(sea_target_hp=sea_target.current_hp, sea_target_shields=sea_target.total_shields(),
                      actual_defense=sea_target.stat('defense'), sea_damage_receipts=witness.hits,
                      loaded_fields=[effect.name for effect in board.field_effects])
        self.assertEqual((sea_target.current_hp, sea_target.total_shields(), corner.current_hp, friendly.current_hp),
                         (7.5, 0, 7, 8))
        self.play(board, dict(type='move', unit_id=ship.unit_id, x=4, y=8))
        self.assertFalse(board.unit_in_weather('大海', ship))
        self.assertEqual((ship.stat('speed'), rider.position, rider.normal_move_actions_used),
                         (3, Position(4, 8), 0))
        area = next(t for t in ship.traits if t.name == '四脚巨船炮击')
        self.assertTrue(all(len(cells) == 4 for _, cells in area.patterns(board, ship)))
        self.evidence(land_blocked_no_hp_loss=True, sea_half_pierce=0.5, sea_far_corner_damage=1,
                      friendly_unchanged=True, speed=[3, 7, 3], actual_mounted_landing=rider.position.to_dict(),
                      sea_damage_receipts=witness.hits)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
            verified_components=['YashaMountedStartTrait', 'YashaShipSeaTrait', 'YashaShipAreaAttack'],
            component_samples={'YashaMountedStartTrait': entrance_ms, 'YashaShipSeaTrait': marine_ms,
                               'YashaShipAreaAttack': marine_ms},
            samples_wall_cpu_ms=[marine_ms], choice=at_sea,
            selection='正式入场自动乘骑，真实造海后执行完整3×3炮击。',
        ))

    def rush_targets_official_rock_with_exact_footprint_and_once_per_rider_turn(self):
        rider, opponent = create_hero('excel_r213', 1), create_hero('bard', 2)
        board, ship, _ = self.board_with_ship(rider, [(rider, 1, 6), (opponent, 14, 3)],
                                             (rider, opponent), big_rock=True)
        terrain = Position(5, 6)
        self.assertIn((terrain.x, terrain.y), board.special_terrain_cells)
        self.assertNotIn((terrain.x, terrain.y), board.blocked_cells)
        self.assertIsNone(board.unit_at(terrain))
        board.blocked_cells.add((3, 1))
        skill = ship.get_skill('yasha_ship_rush')
        action = self.skill(ship, skill.code, **terrain.to_dict())
        follow_up = self.skill(ship, skill.code, x=3, y=1)
        self.save_board(board, rider, '没有单位占据正式大石头选格。起点在左侧，另有实在硬地形供下个本人轮重试。')
        self.evidence(target=terrain.to_dict(), allowed=skill.can_use(board, ship, action),
                      terrain_is_real_big_rock=True)
        preview = skill.preview(board, ship)
        self.assertEqual(board.build_queued_action(action).target_unit_ids, [])
        self.play(board, action)
        self.assertIn(terrain.to_dict(), preview['cells'])
        self.assertEqual((ship.position, rider.position, ship.current_mana, ship.normal_move_actions_used),
                         (Position(3, 6), Position(3, 6), 0, 0))
        actual_rock_landing = ship.position.to_dict()
        self.assertTrue(set(board.unit_cells(ship)).isdisjoint({Position(x, y) for x, y in board.special_terrain_cells}))
        self.assertIs(board.mounted_unit_for(rider), ship)
        with self.assertRaises(ActionError):
            board.perform_action(follow_up)
        self.assertEqual(skill.uses_this_turn, 1)
        self.advance(board, rider)
        self.play(board, follow_up)
        self.assertEqual((ship.position, rider.position, skill.uses_this_turn), (Position(3, 2), Position(3, 2), 1))
        self.evidence(actual_rock_landing=actual_rock_landing, next_actual_turn_hard_terrain_landing=ship.position.to_dict(),
                      no_mana_or_normal_move=True, same_turn_second_rejected=True, rider_followed=True)

    def rush_only_reveals_visible_units_and_respects_six_cells_and_blocked_path(self):
        rider = create_hero('excel_r213', 1)
        hidden, far = [create_hero('bard', 2) for _ in range(2)]
        hidden.skills.append(StealthSkill().bind(hidden))
        board, ship, _ = self.board_with_ship(rider, [(rider, 3, 5), (hidden, 10, 5), (far, 11, 6)],
                                             (hidden, rider, far))
        self.play(board, self.skill(hidden, 'stealth'))
        self.assertTrue(hidden.is_stealthed())
        self.assertFalse(board.unit_can_be_selected(hidden, actor=ship)[0])
        self.advance(board, rider)
        board.special_terrain_cells.add((10, 5))
        board.blocked_cells.add((7, 5))
        skill = ship.get_skill('yasha_ship_rush')
        sixth = self.skill(ship, skill.code, x=10, y=5)
        beyond = self.skill(ship, skill.code, x=11, y=6)
        preview = skill.preview(board, ship)
        self.assertEqual((board.unit_distance_to_cell(ship, Position(10, 5)),
                          board.unit_distance_to_cell(ship, Position(11, 6))), (6, 7))
        self.assertIn({'x': 10, 'y': 5}, preview['cells'])
        self.assertNotIn({'x': 11, 'y': 6}, preview['cells'])
        with self.assertRaises(ActionError):
            board.perform_action(beyond)
        self.assertEqual((ship.position, skill.uses_this_turn), (Position(3, 5), 0))
        self.assertEqual(board.build_queued_action(sixth).target_unit_ids, [])
        self.play(board, sixth)
        self.assertEqual((ship.position, rider.position, hidden.is_stealthed()),
                         (Position(5, 5), Position(5, 5), True))
        self.evidence(sixth_terrain_valid=True, seventh_unit_rejected=True,
                      real_partial_landing=ship.position.to_dict(), hidden_still_hidden=True,
                      quoted_preview_target_ids=preview['target_unit_ids'])
        self.assertNotIn(hidden.unit_id, preview['target_unit_ids'])

    def actual_overlapping_seas_do_not_stack_and_last_expiry_restores_land(self):
        rider = create_hero('excel_r213', 1)
        upper, lower = [create_hero('excel_r272', 1) for _ in range(2)]
        target = create_hero('bard', 2)
        board, ship, _ = self.board_with_ship(rider, [(rider, 4, 5), (upper, 2, 4), (lower, 2, 7),
                                                     (target, 8, 5)], (upper, lower, rider, target))
        target.current_hp = target.max_health = 8
        target.base_stats.defense = 6
        for mage, cells in [(upper, [(x, y) for x in range(2, 7) for y in range(3, 8)]),
                            (lower, [(x, y) for x in range(3, 8) for y in range(4, 9)])]:
            if board.current_turn_unit() is not mage:
                self.advance(board, mage)
            self.play(board, self.skill(mage, 'water_home', cells=[dict(x=x, y=y) for x, y in cells]))
        def seas():
            return [field for field in board.field_effects if getattr(field, 'weather_name', None) == '大海']

        self.assertEqual(len(seas()), 2)
        self.advance(board, rider)
        self.assertEqual(ship.stat('speed'), 7)
        self.play(board, cannon(ship, 8, 5))
        self.assertEqual(target.current_hp, 7.5)
        stages = [(len(seas()), ship.stat('speed'))]
        change_on = []
        for turn in range(1, 7):
            self.play(board, {'type': 'end_turn'})
            state = (len(seas()), ship.stat('speed'))
            if state != stages[-1]:
                stages.append(state)
                change_on.append(turn)
        self.assertEqual(stages, [(2, 7), (1, 7), (0, 3)])
        self.assertEqual(change_on, [3, 4])
        self.advance(board, rider)
        queued = board.build_queued_action(cannon(ship, 8, 5))
        self.assertFalse(queued.payload.get('half_ignore_shield'))
        self.assertEqual(len(queued.payload['attack_cells']), 4)
        self.evidence(actual_weather_steps=stages, leave_after_global_turns_from_test_start=change_on,
                      already_elapsed_at_test_start=[2, 1], non_stacking_attack=0.5, expired_cannon_cells=4)

    def sea_changes_both_sides_skill_power_and_allows_actual_crossing_of_occupied_cells(self):
        rider, mage = create_hero('excel_r213', 1), create_hero('excel_r272', 1)
        obstacle, foreign, paid_target = (create_hero('bard', team) for team in (1, 2, 2))
        foreign.skills.append(PierceSkill().bind(foreign))
        foreign.base_stats.attack = 6
        for unit in (paid_target, foreign):
            unit.current_hp = unit.max_health = 8
        paid_target.base_stats.defense = 4
        board, ship, _ = self.board_with_ship(rider, [(rider, 4, 5), (mage, 2, 3), (obstacle, 6, 5),
                                                     (paid_target, 3, 5), (foreign, 4, 8)],
                                             (mage, foreign, rider, paid_target))
        board.blocked_cells.add((9, 5))
        ship.current_hp = ship.max_health = 8
        self.save_board(board, rider, '同盘有海和无海的通用技能攻差，及船实际驶过中间单位而全身停在空格。')
        west = self.skill(rider, 'pierce', cells=[dict(x=3, y=5), dict(x=2, y=5)])
        north = self.skill(foreign, 'pierce', cells=[dict(x=4, y=7), dict(x=4, y=6)])
        rush = self.skill(ship, 'yasha_ship_rush', x=9, y=5)

        def settle_skills(world):
            owner, boat, enemy, target = (world.get_unit(unit.unit_id) for unit in (rider, ship, foreign, paid_target))
            self.advance(world, enemy)
            self.assertEqual(world.build_queued_action(north).target_unit_ids, [boat.unit_id])
            before = boat.current_hp
            self.play(world, north)
            foreign_damage = before - boat.current_hp
            self.advance(world, owner)
            self.play(world, west)
            self.assertEqual(owner.current_mana, 2.5)
            return [8 - target.current_hp, foreign_damage, boat.stat('speed')]

        dry = self.restore()
        self.assertEqual(settle_skills(dry), [0.5, 0.5, 3])
        with self.assertRaises(ActionError):
            dry.perform_action(rush)
        self.assertEqual(dry.get_unit(ship.unit_id).position, Position(4, 5))
        sea = self.skill(mage, 'water_home', cells=[dict(x=x, y=y) for x in range(2, 7) for y in range(4, 9)])
        self.play(board, sea)
        self.assertEqual(settle_skills(board), [1, 0.25, 7])
        self.play(board, rush)
        self.assertEqual((ship.position, rider.position, obstacle.position),
                         (Position(7, 5), Position(7, 5), Position(6, 5)))
        self.assertTrue(set(board.unit_cells(ship)).isdisjoint(board.unit_cells(obstacle)))
        self.assertIs(board.mounted_unit_for(rider), ship)
        self.evidence(rider_skill_damage_dry_and_sea=[0.5, 1], foreign_skill_damage_dry_and_sea=[0.5, 0.25],
                      dry_crossing_refused=True, wet_crossing_completed=True, final_whole_body_anchor=ship.position.to_dict())
