"""R204 route, free-use tracking and Rage resolution through public actions."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_hammer_dragon_native_edges import HammerDragonNativeEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SpearDragonNativeEdges(HammerDragonNativeEdges):
    @staticmethod
    def outcome(**values):
        atomic_json(Path('outcome.json'), values)

    @staticmethod
    def choose(actor, option):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=option)

    def step(self, board, actor, x, y, index, rolled):
        pending = board.pending_damage_choice
        self.assertIsNotNone(pending)
        self.assertEqual((pending['kind'], pending['action_name']),
                         ('required_placement', f'DRDUSH第{index}/{rolled}步'))
        option = f'{x},{y}'
        self.assertIn(option, pending['options'])
        board.perform_action(self.choose(actor, option))

    def public_dice_path_hits_both_sides_once_and_checks_required_steps(self):
        spear, shared, last, friend = (create_hero(code, side) for code, side in (
            ('excel_r204', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.fixture([(spear, Position(5, 5)), (shared, Position(6, 6)),
                              (last, Position(8, 6)), (friend, Position(7, 4))],
                             (spear, shared, last, friend))
        spear.current_mana = 0
        spear.base_stats.attack = 4
        for unit in (shared, last, friend):
            unit.base_stats.defense = 3
            unit.current_hp = unit.max_health = 10
            unit.current_mana = 0
        wall = Position(6, 4)
        board.blocked_cells.add((wall.x, wall.y))
        random.seed(1)  # The public six-sided die gives 2.
        board.perform_action(self.skill(spear, 'drdush'))
        self.assertNotIn('6,4', board.pending_damage_choice['options'])
        for invalid in ('decline', '6,4', '7,5'):
            with self.assertRaises(ActionError):
                board.perform_action(self.choose(spear, invalid))
        self.step(board, spear, 6, 5, 1, 2)
        self.step(board, spear, 7, 5, 2, 2)
        self.settle(board)
        self.outcome(path=[[6, 5], [7, 5]], die=2, end=spear.position.to_dict(),
                     hp=[unit.current_hp for unit in (shared, last, friend)],
                     ordinary_moves=spear.normal_move_actions_used,
                     public_die=[line for line in board.logs if 'DRDUSH掷出' in line])
        self.assertEqual(spear.position, Position(7, 5))
        self.assertIsNone(board.pending_damage_choice)
        self.assertEqual(spear.normal_move_actions_used, 0)
        self.assertEqual(spear.current_mana, 0)
        self.assertEqual([unit.current_hp for unit in (shared, last, friend)], [9, 9, 9])

    def a_cancelled_step_does_not_hit_the_unchanged_origin_ring(self):
        spear, wisp, adjacent = (create_hero(code, side) for code, side in (
            ('excel_r204', 1), ('excel_r353', 2), ('bard', 2)))
        origin = Position(5, 5)
        board = self.fixture([(spear, origin), (wisp, Position(10, 8)),
                              (adjacent, Position(5, 6))], (wisp, spear, adjacent))
        adjacent.current_hp = adjacent.max_health = 10
        adjacent.current_mana = 0
        adjacent.base_stats.defense = 3
        spear.base_stats.attack = 4
        self.play(board, self.skill(wisp, 'poltergeist'))
        self.advance(board, spear)
        self.assertTrue(spear.has_status('骚灵现象'))
        spear.current_mana = 0
        random.seed(2)  # Public 1, then Poltergeist rejects the only proposed move.
        board.perform_action(self.skill(spear, 'drdush'))
        self.step(board, spear, 6, 5, 1, 1)
        self.settle(board)
        events = [line for line in board.logs if '骚灵' in line or 'DRDUSH' in line]
        self.outcome(end=spear.position.to_dict(), foe_hp=adjacent.current_hp,
                     moved=spear.moved_this_turn, events=events)
        self.assertTrue(any('骚灵' in line and '失败' in line for line in events))
        self.assertEqual((spear.position, spear.moved_this_turn, adjacent.current_hp), (origin, False, 10))

    def periodic_and_stationary_rush_only_lock_walk_after_the_stationary_cast(self):
        spear, reactor, witness = (create_hero(code, side) for code, side in (
            ('excel_r204', 1), ('excel_r231', 2), ('bard', 2)))
        board = self.fixture([(spear, Position(5, 5)), (reactor, Position(6, 5)),
                              (witness, Position(10, 8))], (spear, reactor, witness))
        spear.base_stats.attack = 4
        spear.current_mana, reactor.current_mana = 0, 1
        reactor.base_stats.defense = 3
        rush = spear.get_skill('drdush')
        attack = dict(type='attack', unit_id=spear.unit_id, target_unit_id=reactor.unit_id)
        board.perform_action(attack)
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), reactor.unit_id)
        self.assertIn('knockback', {option.action_code for option in pending.options_by_unit[reactor.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
        self.assertEqual((spear.position, spear.moved_this_turn, spear.normal_move_actions_used),
                         (Position(4, 5), True, 0))
        turn0 = board.turn_number
        command = self.skill(spear, 'drdush')
        random.seed(2)
        board.perform_action(command)
        self.step(board, spear, 4, 6, 1, 1)
        self.settle(board)
        self.assertEqual((spear.position, spear.current_mana, rush.uses_this_turn),
                         (Position(4, 6), 0, 1))
        self.assertTrue(board.action_snapshot_for(spear)['can_move'])
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.advance(board, spear)
        self.assertFalse(spear.moved_this_turn)
        turn1 = board.turn_number
        random.seed(2)
        units = len(board.all_units())
        self.assertEqual(units, 30)
        wall, cpu = perf_counter(), process_time()
        board.perform_action(command)
        self.step(board, spear, 5, 6, 1, 1)
        self.settle(board)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((spear.position, spear.current_mana, spear.normal_move_actions_used),
                         (Position(5, 6), 0, 0))
        self.assertFalse(board.action_snapshot_for(spear)['can_move'])
        next_cell = Position(5, 7)
        with self.assertRaisesRegex(ActionError, '原地冲锋'):
            board.perform_action(self.move(spear, next_cell))
        self.assertEqual((spear.position, board.turn_number, spear.normal_move_actions_used),
                         (Position(5, 6), turn1, 0))
        spear.current_mana = 1.5
        random.seed(2)
        board.perform_action(command)
        self.step(board, spear, next_cell.x, next_cell.y, 1, 1)
        self.settle(board)
        self.assertEqual((spear.position, spear.current_mana, rush.uses_this_turn, spear.normal_move_actions_used),
                         (next_cell, 0, 2, 0))
        self.advance(board, spear)
        self.assertTrue(board.action_snapshot_for(spear)['can_move'])
        self.play(board, self.move(spear, Position(4, 7)))
        self.assertEqual((spear.position, spear.normal_move_actions_used), (Position(4, 7), 1))
        spear.current_mana = 0
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.advance(board, spear)
        self.play(board, self.move(spear, Position(4, 8)))
        spear.current_mana = 0
        random.seed(2)
        board.perform_action(command)
        self.step(board, spear, 5, 8, 1, 1)
        self.settle(board)
        self.assertEqual((spear.position, spear.current_mana, rush.uses_this_turn), (Position(5, 8), 0, 1))
        self.assertEqual(rush.last_periodic_free_turn, rush.owner_turns_started)
        spear.current_mana = 1.5
        body = spear.position
        board.blocked_cells.update((body.x + dx, body.y + dy)
                                   for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.assertEqual((spear.current_mana, rush.uses_this_turn, board.pending_damage_choice), (1.5, 1, None))
        self.outcome(forced_final=[4, 5], periodic_turn=turn0, stationary_turn=turn1,
                     normal_rejected_at=[5, 6], paid_rush_to=next_cell.to_dict(), paid_rush_fee=1.5,
                     next_turn_walk_to=[4, 7], ordinary_used_in_stationary_turn=0)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units, seed=2,
                    choice=command, samples_wall_cpu_ms=[sample], verified_components=['StationaryRushTrait'],
                    selection='原地资格免费冲锋实际完成一步。普通移动被锁，随后同轮的付费冲锋仍完成新的一步。'))

    def rage_tracks_four_own_turns_and_preserves_actual_innate_magic_immunity(self):
        spear, mage, rewriter, innate, enemy, ordinary, far = (
            create_hero(code, side) for code, side in (
                ('excel_r204', 1), ('excel_r205', 1), ('excel_r380', 1), ('excel_r088', 1),
                ('excel_r203', 2), ('bard', 2), ('excel_r154', 2)))
        board = self.fixture([(spear, Position(6, 6)), (mage, Position(4, 6)),
                              (rewriter, Position(6, 3)), (innate, Position(6, 5)),
                              (enemy, Position(8, 6)), (ordinary, Position(6, 8)),
                              (far, Position(11, 8))],
                             (rewriter, mage, spear, enemy, innate, ordinary, far), reserved=1)
        self.assertEqual(innate.race, '精灵')
        self.assertTrue(innate.magic_immunity)
        self.play(board, self.skill(rewriter, 'moon_dark_side', target_unit_id=innate.unit_id,
                                    option_code='古龙'))
        self.assertEqual(innate.race, '古龙')
        self.advance(board, mage)
        summon = mage.get_skill('dragon_plush')
        destination = Position(4, 5)
        self.assertIn(destination, summon.legal_cells(board, mage))
        walls = {(cell.x, cell.y) for cell in summon.legal_cells(board, mage) if cell != destination}
        board.blocked_cells.update(walls)
        self.cast_die_one(board, self.skill(mage, summon.code))
        board.blocked_cells.difference_update(walls)
        child, = [unit for unit in board.units.values() if unit.is_summon and unit.summoner_id == mage.unit_id]
        self.assertEqual((child.position, board.unit_turn_slot_id(child)), (destination, mage.unit_id))
        self.advance(board, spear)
        self.assertEqual(len(board.units), 30)
        command = self.skill(spear, 'spear_dragon_rage')
        recipients = (spear, mage, child, enemy, innate)
        everyone = (*recipients, ordinary, far)
        prior = {unit.unit_id: (unit.stat('attack'), unit.stat('speed'), unit.magic_immunity)
                 for unit in everyone}
        self.assertFalse(prior[spear.unit_id][2])
        self.assertTrue(prior[innate.unit_id][2])
        queued = board.build_queued_action(command)
        self.assertCountEqual(queued.target_unit_ids, [unit.unit_id for unit in recipients])
        units = len(board.all_units())
        self.assertEqual(units, 30)
        wall, cpu = perf_counter(), process_time()
        self.play(board, command)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        for unit in recipients:
            attack, speed, _ = prior[unit.unit_id]
            self.assertEqual((unit.stat('attack'), unit.stat('speed'), unit.magic_immunity),
                             (attack + 2, speed + 2, True))
        for unit in (ordinary, far):
            self.assertEqual((unit.stat('attack'), unit.stat('speed'), unit.magic_immunity), prior[unit.unit_id])

        def durations():
            statuses = [unit.get_status('矛星龙怒') for unit in recipients]
            return tuple(status.duration if status is not None else None for status in statuses)

        clocks = [durations()]
        self.assertEqual(clocks[0], (5, 4, 4, 4, 4))
        self.advance(board, enemy)
        enemy.base_stats.attack_range = 2
        spear.current_mana = 2
        steal = self.skill(enemy, 'drain_mana', target_unit_id=spear.unit_id)
        self.play(board, steal)
        self.assertEqual(spear.current_mana, 2)
        for ticks in (3, 2, 1, None):
            self.advance(board, spear)
            remaining_self = 1 if ticks is None else ticks + 1
            clocks.append(durations())
            self.assertEqual(clocks[-1], (remaining_self, ticks, ticks, ticks, ticks))
        self.advance(board, spear)
        clocks.append(durations())
        self.assertEqual(clocks[-1], (None,) * 5)
        restored = {unit.unit_id: (unit.stat('attack'), unit.stat('speed'), unit.magic_immunity)
                    for unit in everyone}
        self.assertEqual(restored, prior)
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.advance(board, enemy)
        spear.current_mana = 2
        self.play(board, steal)
        self.assertEqual(spear.current_mana, 1)
        self.outcome(clocks=clocks, units=30, child=child.unit_id, innate_still_immune=innate.magic_immunity,
                     drained_during_rage=0, drained_after_rage=1, recast_blocked=True)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units, seed=self.audit_spec['seed'],
                    choice=command, samples_wall_cpu_ms=[sample], verified_components=['SpearRageStatus'],
                    selection='真实龙怒增加适用双方及召唤物攻速和魔免，四个完整受体轮后移除'))

    def rage_applies_only_to_staying_original_recipients(self):
        spear, reactor, old_edge, shifted_edge, late, leaver = (create_hero(code, side) for code, side in (
            ('excel_r204', 1), ('excel_r231', 2), ('excel_r203', 1),
            ('excel_r203', 1), ('excel_r203', 1), ('excel_r203', 1)))
        origin, pushed = Position(6, 6), Position(5, 6)
        board = self.fixture([(spear, origin), (reactor, Position(7, 6)), (old_edge, Position(8, 8)),
                              (shifted_edge, Position(3, 4)), (late, Position(9, 4)), (leaver, Position(4, 7))],
                             (spear, reactor, old_edge, shifted_edge, late, leaver))
        reactor.current_mana = 1
        board.perform_action(self.skill(spear, 'spear_dragon_rage'))
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), reactor.unit_id)
        self.assertIn('knockback', {option.action_code for option in pending.options_by_unit[reactor.unit_id]})
        self.assertCountEqual(pending.queued_action.target_unit_ids,
                              [spear.unit_id, reactor.unit_id, old_edge.unit_id, leaver.unit_id])
        self.assertEqual(len(pending.queued_action.target_cells), 25)
        into_original = Position(8, 4)
        self.assertIn(into_original, pending.queued_action.target_cells)
        transit = board.move_unit(late, into_original, via_skill=True, forced=True, max_distance=1)
        self.assertFalse(transit.cancelled)
        leaving = board.move_unit(leaver, Position(3, 7), via_skill=True, forced=True, max_distance=1)
        self.assertFalse(leaving.cancelled)
        self.assertIs(board.pending_chain, pending)
        self.play(board, dict(type='chain_react', unit_id=reactor.unit_id, action_code='knockback'))
        observed = dict(origin=origin.to_dict(), caster=spear.position.to_dict(), paid=1-reactor.current_mana,
                        old_edge=old_edge.magic_immunity, shifted_edge=shifted_edge.magic_immunity,
                        entrant=late.magic_immunity, leaver=leaver.magic_immunity)
        self.outcome(**observed)
        self.assertEqual(observed, dict(origin=origin.to_dict(), caster=pushed.to_dict(), paid=1,
                                        old_edge=True, shifted_edge=False, entrant=False, leaver=False))

    def rage_explicitly_includes_caster_after_a_real_race_rewrite(self):
        spear, ally, rewriter, witness = (create_hero(code, side) for code, side in (
            ('excel_r204', 1), ('excel_r203', 1), ('excel_r380', 2), ('bard', 2)))
        board = self.fixture([(spear, Position(6, 5)), (ally, Position(4, 5)),
                              (rewriter, Position(7, 5)), (witness, Position(9, 7))],
                             (rewriter, spear, ally, witness))
        self.play(board, self.skill(rewriter, 'moon_dark_side', target_unit_id=spear.unit_id,
                                    option_code='人类'))
        self.assertEqual(spear.race, '人类')
        self.advance(board, spear)
        attack = spear.stat('attack')
        command = self.skill(spear, 'spear_dragon_rage')
        queued = board.build_queued_action(command)
        self.play(board, command)
        self.outcome(race=spear.race, targets=queued.target_unit_ids,
                     gained_attack=spear.stat('attack') - attack, magic_immunity=spear.magic_immunity)
        self.assertCountEqual(queued.target_unit_ids, [spear.unit_id, ally.unit_id])
        self.assertEqual((spear.stat('attack'), spear.magic_immunity), (attack + 2, True))

