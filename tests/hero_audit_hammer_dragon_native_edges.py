"""R203 actual free-cast and roar interactions."""

from pathlib import Path
import random
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class HammerDragonNativeEdges(MirrorCommonAudit):
    def fixture(self, pieces, order, *, reserved=0):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, cell in pieces:
            board.add_unit(unit, cell)
        for index in range(30 - len(pieces) - reserved):
            reserve = create_hero('bard', 1 + (index % 2))
            board.add_unit(reserve, Position(1 + index % 13, 12 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    @staticmethod
    def move(actor, destination):
        return dict(type='move', unit_id=actor.unit_id, **destination.to_dict())

    def cast_die_one(self, board, command):
        random.seed(2)
        self.play(board, command)

    def free_sources_spend_independently_and_periodic_returns_after_three_owner_turns(self):
        actor, near, far = (create_hero('excel_r203', 1), create_hero('bard', 2), create_hero('bard', 2))
        board = self.fixture([(actor, Position(5, 5)), (near, Position(5, 6)), (far, Position(6, 1))],
                             (actor, near, far))
        for enemy in (near, far):
            enemy.current_hp = enemy.max_health = 20
            enemy.current_mana = 0
            enemy.base_stats.defense = 3
        command = self.skill(actor, 'drsmash')
        smash = actor.get_skill('drsmash')
        actor.current_mana = 0
        self.assertFalse(actor.moved_this_turn)
        first = board.turn_number
        units = len(board.all_units())
        self.assertEqual(units, 30)
        wall, cpu = perf_counter(), process_time()
        self.cast_die_one(board, command)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual((actor.current_mana, near.current_hp, smash.uses_this_turn), (0, 19, 1))
        self.cast_die_one(board, command)
        self.assertEqual((actor.current_mana, near.current_hp, smash.uses_this_turn), (0, 18, 2))
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.assertEqual(smash.uses_this_turn, 2)
        actor.current_mana = 1.5
        self.cast_die_one(board, command)
        self.assertEqual((actor.current_mana, near.current_hp, smash.uses_this_turn), (0, 17, 3))

        self.advance(board, actor)
        self.play(board, self.move(actor, Position(6, 5)))
        self.assertTrue(actor.moved_this_turn)
        actor.current_mana = 0
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.advance(board, actor)
        actor.current_mana = 1
        self.play(board, self.skill(actor, 'fly_leap', x=6, y=2))
        self.assertEqual((actor.position, actor.current_mana, actor.moved_this_turn), (Position(6, 2), 0, True))
        with self.assertRaises(ActionError):
            board.perform_action(command)
        self.advance(board, actor)
        self.play(board, self.move(actor, Position(5, 2)))
        actor.current_mana = 0
        self.cast_die_one(board, command)
        self.assertEqual((actor.current_mana, far.current_hp, smash.uses_this_turn), (0, 19, 1))
        atomic_json(Path('outcome.json'), dict(start_turn=first, return_turn=board.turn_number,
                                             same_turn_paid_after_two_free=True,
                                             native_walk_and_leap_remove_stationary_permission=True,
                                             remaining_target_hp=[near.current_hp, far.current_hp]))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units,
                    seed=2, choice=command, samples_wall_cpu_ms=[sample],
                    verified_components=['StationarySmashTrait'],
                    selection='首个正式重锤消耗原地免费资格并造成一段实伤'))

    def stationary_free_cast_blocks_walk_but_allows_flight(self):
        branches = []
        for action_kind in ('walk', 'fly_leap'):
            actor, enemy = create_hero('excel_r203', 1), create_hero('bard', 2)
            board = self.fixture([(actor, Position(5, 5)), (enemy, Position(5, 6))], (actor, enemy))
            enemy.current_hp = enemy.max_health = 20
            enemy.current_mana = 0
            enemy.base_stats.defense = 3
            command = self.skill(actor, 'drsmash')
            self.play(board, self.move(actor, Position(6, 5)))
            actor.current_mana = 0
            self.cast_die_one(board, command)
            self.assertEqual((enemy.current_hp, actor.current_mana), (19, 0))
            self.advance(board, actor)
            actor.current_mana = 0 if action_kind == 'walk' else 1
            mana = actor.current_mana
            before = enemy.current_hp
            self.cast_die_one(board, command)
            self.assertEqual((enemy.current_hp, actor.current_mana, actor.moved_this_turn), (before - 1, mana, False))
            turn = board.turn_number
            offered_walk = board.action_snapshot_for(actor)['can_move']
            expected = Position(7, 5) if action_kind == 'walk' else Position(6, 2)
            action = (self.move(actor, expected) if action_kind == 'walk'
                      else self.skill(actor, action_kind, **expected.to_dict()))
            rejected = None
            try:
                self.play(board, action)
            except ActionError as exc:
                rejected = str(exc)
            branches.append(dict(type=action_kind, cast_damage=1, start_mana=mana,
                                 mana_after_smash=mana, after_move_mana=actor.current_mana,
                                 final_cell=actor.position.to_dict(), same_owner_turn=board.turn_number == turn,
                                 rejected=rejected, offered_walk=offered_walk,
                                 ordinary_used=actor.normal_move_actions_used))
            self.advance(board, actor)
            self.assertTrue(board.action_snapshot_for(actor)['can_move'])
            next_cell = actor.position.offset(1, 0)
            self.play(board, self.move(actor, next_cell))
            self.assertEqual(actor.position, next_cell)
        atomic_json(Path('outcome.json'), dict(stationary_then_move=branches))
        walk, flight = branches
        self.assertIn('原地重锤', walk['rejected'] or '')
        self.assertEqual((walk['final_cell'], flight['final_cell']), (Position(6, 5).to_dict(), Position(6, 2).to_dict()))
        self.assertEqual((walk['after_move_mana'], flight['after_move_mana'], flight['rejected']), (0, 0, None))
        self.assertTrue(all(not branch['offered_walk'] and branch['same_owner_turn'] and branch['ordinary_used'] == 0
                            for branch in branches))

    def roar_applies_on_both_sides_and_real_dragon_summon_expires_on_root_clock(self):
        actor, mage, enemy, distant, ordinary = (create_hero(code, side) for code, side in (
            ('excel_r203', 1), ('excel_r205', 1), ('excel_r154', 2), ('excel_r154', 2), ('bard', 2)))
        board = self.fixture([(actor, Position(6, 6)), (mage, Position(4, 6)), (enemy, Position(8, 6)),
                              (distant, Position(11, 8)), (ordinary, Position(6, 8))],
                             (mage, actor, enemy, distant, ordinary), reserved=1)
        summon = mage.get_skill('dragon_plush')
        wanted = Position(4, 5)
        self.assertIn(wanted, summon.legal_cells(board, mage))
        walls = {(cell.x, cell.y) for cell in summon.legal_cells(board, mage) if cell != wanted}
        board.blocked_cells.update(walls)
        self.cast_die_one(board, self.skill(mage, summon.code))
        board.blocked_cells.difference_update(walls)
        child, = [unit for unit in board.units.values()
                  if unit.is_summon and unit.summoner_id == mage.unit_id]
        self.assertEqual((child.position, board.unit_turn_slot_id(child)), (wanted, mage.unit_id))
        self.assertEqual(len(board.units), 30)
        self.advance(board, actor)
        roar = self.skill(actor, 'hammer_dragon_roar')
        chosen = board.build_queued_action(roar)
        self.assertCountEqual(chosen.target_unit_ids, [unit.unit_id for unit in (actor, mage, child, enemy)])
        observed = (actor, mage, child, enemy, distant, ordinary)
        initial = {unit.unit_id: (unit.stat('defense'), unit.stat('speed')) for unit in observed}
        self.play(board, roar)
        for unit in (actor, mage, child, enemy):
            self.assertEqual((unit.stat('defense'), unit.stat('speed')),
                             tuple(value + 2 for value in initial[unit.unit_id]))
        for unit in (distant, ordinary):
            self.assertEqual((unit.stat('defense'), unit.stat('speed')), initial[unit.unit_id])
            self.assertFalse(unit.has_status('锤星龙吼'))

        def durations():
            return tuple(unit.get_status('锤星龙吼').duration
                         if unit.get_status('锤星龙吼') is not None else None
                         for unit in (actor, mage, child, enemy))

        indexed = [durations()]
        self.assertEqual(indexed[0], (5, 4, 4, 4))
        for expected in ((4, 3, 3, 3), (3, 2, 2, 2), (2, 1, 1, 1),
                         (1, None, None, None), (None, None, None, None)):
            self.advance(board, actor)
            indexed.append(durations())
            self.assertEqual(indexed[-1], expected)
        for unit in observed:
            self.assertEqual((unit.stat('defense'), unit.stat('speed')), initial[unit.unit_id])
        with self.assertRaises(ActionError):
            board.perform_action(roar)
        atomic_json(Path('outcome.json'), dict(actual_units=30, authentic_child=child.unit_id,
                                             targets=chosen.target_unit_ids, clocks=indexed,
                                             ultimate_still_spent=True))

    def roar_never_grants_nondamaging_mana_drain_half_piercing(self):
        actor, enemy = create_hero('excel_r203', 1), create_hero('bard', 2)
        board = self.fixture([(actor, Position(5, 5)), (enemy, Position(6, 5))], (actor, enemy))
        actor.current_mana = 0
        enemy.current_mana, enemy.shields = 2, 1
        self.play(board, self.skill(actor, 'hammer_dragon_roar'))
        self.assertTrue(actor.has_status('锤星龙吼'))
        drain = self.skill(actor, 'drain_mana', target_unit_id=enemy.unit_id)
        queued = board.build_queued_action(drain)
        self.play(board, drain)
        actual = dict(half=bool(queued.payload.get('half_ignore_shield')), own_mana=actor.current_mana,
                      enemy_mana=enemy.current_mana, enemy_shields=enemy.total_shields())
        atomic_json(Path('outcome.json'), actual)
        self.assertEqual(actual, dict(half=False, own_mana=0, enemy_mana=2, enemy_shields=0))

    def roaring_smash_segments_offer_normal_chain_through_shield_and_deal_half_piercing_damage(self):
        actor, enemy = create_hero('excel_r203', 1), create_hero('excel_r174', 2)
        board = self.fixture([(actor, Position(5, 5)), (enemy, Position(6, 5))], (actor, enemy))
        enemy.current_hp = enemy.max_health = 10
        enemy.current_mana, enemy.shields, enemy.base_stats.defense = 2, 1, 4
        self.play(board, self.skill(actor, 'hammer_dragon_roar'))
        self.assertTrue(actor.has_status('锤星龙吼'))
        random.seed(2)
        command = self.skill(actor, 'drsmash')
        units = len(board.all_units())
        self.assertEqual(units, 30)
        wall, cpu = perf_counter(), process_time()
        board.perform_action(command)
        stages = []
        while board.pending_chain is not None:
            chain = board.pending_chain
            queued = chain.queued_action
            stages.append(dict(kind=queued.action_type, display=queued.display_name,
                               half=bool(queued.payload.get('half_ignore_shield')),
                               choices=[option.action_code for option in chain.options_by_unit.get(enemy.unit_id, ())]))
            board.perform_action({'type': 'chain_skip'})
        self.settle(board)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        expected = 10 - board.damage_rule.calculate_damage(actor.stat('attack') - 1, enemy.stat('defense'))
        atomic_json(Path('outcome.json'), dict(stages=stages, hp=enemy.current_hp, shield=enemy.total_shields(),
                                             expected_hp=expected))
        self.assertEqual((enemy.current_hp, enemy.total_shields()), (expected, 0))
        segments = [item for item in stages if item['kind'] == 'skill_effect' and item['display'] == 'DRSMASH第1击']
        self.assertEqual(len(segments), 1)
        self.assertTrue(segments[0]['half'])
        self.assertIn('protection', segments[0]['choices'])
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units,
                    seed=2, choice=command, samples_wall_cpu_ms=[sample],
                    verified_components=['HammerRoarStatus'],
                    selection='实际跳过防守连锁后，龙吼令重锤一段半破魔耗盾并造成生命伤害'))

    def both_area_basic_and_drsmash_count_actual_covered_body_cells(self):
        branches = []
        for code in ('basic', 'drsmash'):
            actor, large = create_hero('excel_r203', 1), create_hero('excel_r197', 2)
            board = self.fixture([(actor, Position(5, 5)), (large, Position(6, 5))], (actor, large))
            large.current_hp = large.max_health = 10
            large.current_mana, large.base_stats.defense = 0, 4
            action = (dict(type='attack', unit_id=actor.unit_id, cells=[dict(x=6, y=4)])
                      if code == 'basic' else self.skill(actor, code))
            queued = board.build_queued_action(action)
            cells = queued.target_cells or board.payload_positions(queued.payload, 'attack_cells')
            self.assertEqual(board.unit_hit_count_for_cells(large, cells), 2)
            self.cast_die_one(board, action)
            damage = 10 - large.current_hp
            branches.append(dict(code=code, covered=2, damage=damage, remaining=large.current_hp,
                                 expected=board.damage_rule.calculate_damage(actor.stat('attack') + 1, 4)))
        atomic_json(Path('outcome.json'), dict(branches=branches))
        for branch in branches:
            self.assertEqual(branch['damage'], branch['expected'])

    def drsmash_rechecks_current_attack_for_a_later_open_segment(self):
        from wujiang.tactical.heroes.common import StatModifierStatus

        actor, enemy = create_hero('excel_r203', 1), create_hero('excel_r174', 2)
        board = self.fixture([(actor, Position(5, 5)), (enemy, Position(6, 5))], (actor, enemy))
        enemy.current_hp = enemy.max_health = 10
        enemy.current_mana, enemy.base_stats.defense = 2, 4
        stages = []
        with patch.object(board, 'roll_die', return_value=2):
            board.perform_action(self.skill(actor, 'drsmash'))
            while board.pending_chain is not None:
                action = board.pending_chain.queued_action
                if action.display_name == 'DRSMASH第2击':
                    self.assertEqual(enemy.current_hp, 9.5)
                    actor.add_status(StatModifierStatus('定向复测攻＋1', attack_delta=1), source=actor)
                    self.assertEqual(actor.stat('attack'), 5)
                stages.append(action.display_name)
                board.perform_action({'type': 'chain_skip'})
        self.settle(board)
        atomic_json(Path('outcome.json'), dict(stages=stages, attack_after_change=actor.stat('attack'),
                                             actual_enemy_hp=enemy.current_hp))
        self.assertIn('DRSMASH第1击', stages)
        self.assertIn('DRSMASH第2击', stages)
        self.assertEqual(enemy.current_hp, 8.5)
