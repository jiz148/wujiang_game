"""R213 formal rider movement, mount defeat/rebuild and timed ship repair."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.yasha_ship import YashaShipRecovery
from wujiang.tactical.rooms.ai_acceleration import _id_state
from wujiang.tools.ai_stress import atomic_json


class YashaMount(MirrorCommonAudit):
    def arena(self, pieces, order, *, units=None):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = Battle(width=18, height=18)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        for unit, xy in pieces:
            battle.add_unit(unit, Position(*xy))
        if units is not None:
            for i in range(units - len(battle.all_units())):
                filler = create_hero('bard', 1 + i % 2)
                filler.current_mana = 0
                battle.add_unit(filler, Position(1 + i % 15, 14 + i // 15))
            self.assertEqual(len(battle.all_units()), units)
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), order[0])
        return battle

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(owner, x, y):
        return dict(type='move', unit_id=owner.unit_id, x=x, y=y)

    @staticmethod
    def recovery(ship):
        return next(item for item in ship.traits if isinstance(item, YashaShipRecovery))

    def native_ship_walks_with_rider_and_rider_decides_to_leave_and_reboard(self):
        rider, enemy = create_hero('excel_r213', 1), create_hero('bard', 2)
        battle = self.arena([(rider, (4, 4)), (enemy, (14, 8))], (rider, enemy), units=30)
        ship = battle.mounted_unit_for(rider)
        self.assertIsNotNone(ship)
        self.assertEqual((battle.unit_turn_slot_id(ship), ship.summoner_id, ship.mount_owner_id),
                         (rider.unit_id, rider.unit_id, rider.unit_id))
        self.assertTrue(ship.can_take_turn_actions(battle))
        ship_move = self.move(ship, 6, 4)
        wall, cpu = perf_counter(), process_time()
        self.play(battle, ship_move)
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((ship.position, rider.position, ship.normal_move_actions_used,
                          (rider.normal_move_actions_used, rider.normal_move_steps_used)),
                         (Position(6, 4), Position(6, 4), 1, (0, 0)))
        self.assertIs(battle.effect_recipient(rider), ship)
        self.play(battle, self.move(rider, 7, 5))
        self.assertEqual((rider.position, rider.normal_move_actions_used, ship.position),
                         (Position(7, 5), 1, Position(6, 4)))
        self.assertIs(battle.mounted_unit_for(rider), ship)
        self.advance(battle, rider)
        self.play(battle, self.move(rider, 8, 5))
        self.assertIsNone(battle.mounted_unit_for(rider))
        self.assertIs(battle.effect_recipient(rider), rider)
        self.assertEqual((ship.ridden_by_unit_id, ship.position, ship.alive), (None, Position(6, 4), True))
        self.assertFalse(rider.get_skill('yasha_four_leg_ship').can_use(battle, rider)[0])
        self.advance(battle, rider)
        self.play(battle, self.move(rider, 7, 5))
        self.assertIs(battle.mounted_unit_for(rider), ship)
        self.assertIs(battle.effect_recipient(rider), ship)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(battle.all_units()), seed=self.audit_spec['seed'],
            verified_components=['YashaShipMountTrait'], samples_wall_cpu_ms=[elapsed], choice=ship_move,
            selection='正式普通移动船体，骑手同移且不扣其普通移动次数。',
        ))
        self.evidence(opening_owner_and_slot=rider.unit_id, native_ship=rider.mounted_on_unit_id,
                      movement_carried_rider_without_charging_him=True, moved_inside_kept_riding=True,
                      walked_out_without_moving_ship=True, active_existing_ship_blocks_duplicate=True,
                      own_legal_walk_back_onto_body_remounted=True)

    def real_enemy_hit_and_own_turn_counter_destroy_ship_then_wait_one_own_turn_and_rebuild(self):
        branches = []
        no_preview_mutation = True
        for counter in (False, True):
            rider = create_hero('excel_r213', 1)
            ally = create_hero('bard', 1)
            enemy = create_hero('fire_funeral' if counter else 'bard', 2)
            x = 6 if counter else 8
            battle = self.arena([(rider, (4, 4)), (enemy, (x, 4)), (ally, (12, 8))],
                                (rider, enemy, ally))
            ship = battle.mounted_unit_for(rider)
            self.assertIsNotNone(ship)
            ship.current_hp = 0.25
            rider.current_hp, rider.max_health, rider.current_mana = 2, 4, 0
            enemy.base_stats.attack, enemy.current_mana = 8, 0
            command = self.skill(rider, 'yasha_four_leg_ship', x=3, y=3)
            self.assertFalse(rider.get_skill('yasha_four_leg_ship').can_use(battle, rider)[0])
            if counter:
                battle.perform_action(dict(type='attack', unit_id=ship.unit_id, cells=[{'x': 6, 'y': 4}]))
                chain = battle.pending_chain
                self.assertEqual(chain.current_unit_id(), enemy.unit_id)
                self.assertIn('counter', {choice.action_code for choice in chain.options_by_unit[enemy.unit_id]})
                self.play(battle, dict(type='chain_react', unit_id=enemy.unit_id, action_code='counter'))
                self.assertIs(battle.current_turn_unit(), rider)
            else:
                self.advance(battle, enemy)
                incoming = self.strike(enemy, rider)
                self.assertEqual(battle.build_queued_action(incoming).target_unit_ids, [ship.unit_id])
                self.play(battle, incoming)
                self.assertIs(battle.current_turn_unit(), enemy)
            self.assertNotIn(ship.unit_id, battle.units)
            self.assertIn(ship, battle.destroyed_units)
            self.assertEqual((rider.current_hp, rider.position, rider.player_id), (2, Position(4, 4), 1))
            self.assertIsNone(battle.mounted_unit_for(rider))
            self.assertIs(battle.effect_recipient(rider), rider)
            initial_clock = rider.get_status('四脚巨船重召冷却').duration
            self.assertEqual(initial_clock, 2 if counter else 1)
            with self.assertRaises(ActionError):
                battle.perform_action(command)
            self.advance(battle, rider)
            self.assertEqual(rider.get_status('四脚巨船重召冷却').duration, 1)
            with self.assertRaises(ActionError):
                battle.perform_action(command)
            self.advance(battle, rider)
            self.assertFalse(rider.has_status('四脚巨船重召冷却'))
            skill = rider.get_skill('yasha_four_leg_ship')
            self.assertTrue(skill.can_use(battle, rider, command)[0])
            before = _id_state(), random.getstate(), battle.chess_rng.getstate()
            advertised = skill.preview(battle, rider)
            self.assertEqual(advertised, battle.skill_action_entry(rider, skill)['preview'])
            after = _id_state(), random.getstate(), battle.chess_rng.getstate()
            preserves = before == after
            no_preview_mutation &= preserves
            self.assertIn({'x': 3, 'y': 3}, advertised['cells'])
            self.assertNotIn({'x': 5, 'y': 5}, advertised['cells'])
            with self.assertRaises(ActionError):
                battle.perform_action(self.skill(rider, skill.code, x=5, y=5))
            self.play(battle, command)
            fresh = battle.mounted_unit_for(rider)
            self.assertIsNotNone(fresh)
            self.assertIsNot(fresh, ship)
            self.assertEqual((fresh.stat('attack'), fresh.stat('defense')), (4, 5))
            self.assertEqual((fresh.summoner_id, fresh.mount_owner_id, fresh.player_id,
                              battle.unit_turn_slot_id(fresh)), (rider.unit_id, rider.unit_id, 1, rider.unit_id))
            self.assertEqual((fresh.position, rider.position, rider.current_mana, fresh.current_hp),
                             (Position(3, 3), Position(4, 4), 0, fresh.max_health))
            self.assertEqual(set(battle.unit_cells(fresh)), {Position(x, y) for x in (3, 4) for y in (3, 4)})
            self.assertEqual(self.recovery(fresh).pending, 0)
            self.assertFalse(fresh.can_take_turn_actions(battle))
            self.assertFalse(skill.can_use(battle, rider)[0])
            self.advance(battle, rider)
            self.assertTrue(fresh.can_take_turn_actions(battle))
            branches.append(dict(own_turn_counter=counter, initial_owner_turn_end_count=initial_clock,
                                 first_full_owner_turn_rejected=True, afterwards_rebuilt_mounted=True,
                                 new_ship_free_and_ready_only_next_turn=True, rider_hp_unchanged=2,
                                 preview_unit_id_state_before=before[0], preview_unit_id_state_after=after[0],
                                 preview_random_states_equal=before[1:] == after[1:], previews_pure=preserves))
        self.evidence(branches=branches, all_preview_checks_no_id_consumption=no_preview_mutation)
        self.assertTrue(no_preview_mutation)

    def actual_enemy_hits_stack_next_owner_start_exact_quarters_and_fastening_caps_at_full_hp(self):
        branches = []
        for capped in (False, True):
            rider, supporter, first, second = (create_hero(code, side) for code, side in (
                ('excel_r213', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
            battle = self.arena([(rider, (4, 4)), (supporter, (4, 1)), (first, (8, 4)), (second, (4, 8))],
                                (supporter, first, second, rider), units=30)
            ship = battle.mounted_unit_for(rider)
            self.assertIsNotNone(ship)
            repair = self.recovery(ship)
            rider.current_hp, rider.max_health, rider.current_mana = 2, 4, 0
            ship.current_hp = ship.max_health = 6
            supporter.base_stats.attack, supporter.current_mana = 5, 0
            first.base_attack_actions_per_turn = 2
            for enemy in (first, second):
                enemy.base_stats.attack, enemy.current_mana = (3 if capped else 4), 0
            if not capped:
                self.play(battle, self.strike(supporter, rider))
                self.assertEqual((ship.current_hp, rider.current_hp, repair.pending), (5.5, 2, 0))
            before_enemy = ship.current_hp
            self.advance(battle, first)
            ship.shields = 1
            self.play(battle, self.strike(first, rider))
            self.assertEqual((ship.current_hp, ship.total_shields(), repair.pending), (before_enemy, 0, 0))
            loss = 0.125 if capped else 0.25
            self.play(battle, self.strike(first, rider))
            self.assertEqual((ship.current_hp, repair.pending), (before_enemy - loss, 1))
            self.advance(battle, second)
            self.assertEqual((ship.current_hp, repair.pending), (before_enemy - loss, 1))
            self.play(battle, self.strike(second, rider))
            before_repair = before_enemy - 2 * loss
            self.assertEqual((ship.current_hp, rider.current_hp, repair.pending), (before_repair, 2, 2))
            choice = {'type': 'end_turn'}
            start_wall, start_cpu = perf_counter(), process_time()
            self.play(battle, choice)
            elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
            self.assertIs(battle.current_turn_unit(), rider)
            self.assertTrue(ship.can_take_turn_actions(battle))
            expected = 6 if capped else 5.5
            self.assertEqual((ship.current_hp, rider.current_hp, repair.pending), (expected, 2, 0))
            if not capped:
                atomic_json(Path('trigger.json'), dict(
                    requested_units=30, actual_units=len(battle.all_units()), seed=self.audit_spec['seed'],
                    candidates=1, choice=choice, samples_wall_cpu_ms=[elapsed],
                    verified_components=['YashaShipRecovery'],
                    selection='两名敌军实际分别伤船，交接至夜叉本人回合，旧船实修每层0.25血共0.5',
                ))
            self.advance(battle, rider)
            self.assertEqual((ship.current_hp, repair.pending), (expected, 0))
            branches.append(dict(capped=capped, initial_friendly_hit_ignored=not capped,
                                 blocked_hit_ignored=True, damage_from_two_enemy_heroes=loss,
                                 hp_before_bundled_own_start=before_repair, hp_after=ship.current_hp,
                                 layers_consumed_and_no_extra_repair=True))
        self.evidence(branches=branches, actual_unit_count=30, source_rider_hp_unchanged=True)
