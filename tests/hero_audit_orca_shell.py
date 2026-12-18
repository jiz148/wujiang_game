"""R185's native summoned shell and fish through formal ship-turn actions."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_yaichi_fence import YaichiFenceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OrcaShellAudit(YaichiFenceAudit):
    dash_status = '海螺炮弹直线冲刺中'

    def ship_board(self, targets, *, thirty_after_summon=False):
        ship = create_hero('excel_r185', 1)
        pieces = [(ship, 0, 0), *targets]
        if thirty_after_summon:
            pieces.extend((create_hero('elite_soldier', 1 + index % 2), index % 12, 10 + index // 12)
                          for index in range(29 - len(pieces)))
        board = self.board(pieces, (ship, targets[0][0]), width=12, height=13)
        return board, ship

    def launch(self, board, ship, code='orca_shell'):
        start = core.Position(2, 2)
        self.play(board, self.skill(ship, code, **start.to_dict()))
        craft, = [unit for unit in board.player_units(ship.player_id)
                  if unit.hero_code == code and unit.summoner_id == ship.unit_id]
        self.assertEqual((craft.position, craft.player_id, craft.is_summon, craft.summoner_id),
                         (start, ship.player_id, True, ship.unit_id))
        self.advance(board, ship)
        self.assertIn(craft, board.current_turn_bundle_units())
        return craft

    def shell_standard_prioritizes_real_lethal_crossings_over_safe_empty_advance(self):
        first, broad, lure = (create_hero(code, 2) for code in ('bard', 'excel_r185', 'bard'))
        board, ship = self.ship_board([(first, 4, 2), (broad, 5, 2), (lure, 2, 9)], thirty_after_summon=True)
        for unit, health in ((first, 1), (broad, 10), (lure, 3)):
            unit.max_health = unit.current_hp = health
            unit.current_mana = 0
        craft = self.launch(board, ship)
        self.assertEqual(tuple(craft.stat(stat) for stat in ('attack', 'defense', 'speed', 'attack_range')), (2, 5, 3, 1))
        ship.cannot_move = ship.cannot_attack = ship.cannot_use_skills = True
        winner, empty = self.walk(craft, 8, 2), self.walk(craft, 2, 8)
        east = core.Position(8, 2)
        self.assertEqual((len(board.all_units()), craft.remaining_normal_move_distance(board)), (30, 6))
        self.assertIn(east.to_dict(), next(item['preview']['cells'] for item in
                      board.action_snapshot_for(craft)['actions'] if item['code'] == 'move'))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(craft, 9, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(craft, 5, 2))
        self.save_board(board, craft, '30单位，实召炮弹的东路能穿过残血敌将和连续两格船身，南路邻近诱饵但路径不伤人。')

        empty_world = self.restore()
        self.play(empty_world, empty)
        self.assertEqual((empty_world.get_unit(first.unit_id).current_hp, empty_world.get_unit(broad.unit_id).current_hp,
                          empty_world.get_unit(lure.unit_id).current_hp), (1, 10, 3))

        def settle(world, action, *, measure):
            body = world.get_unit(craft.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('y')), ('move', body.unit_id, 2))
            self.assertIn(action.get('x'), (7, 8))
            before = len(world.logs)
            start, cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - start) * 1000, (process_time() - cpu) * 1000]
            heavy = world.get_unit(broad.unit_id)
            self.assertNotIn(first.unit_id, world.units)
            damage = world.damage_rule.calculate_damage(5, heavy.stat('defense'))
            self.assertEqual((heavy.current_hp, world.get_unit(lure.unit_id).current_hp), (10 - damage, 3))
            self.assertEqual((body.position, body.normal_move_actions_used, body.stat('speed')),
                             (core.Position(action['x'], 2), 1, 6))
            self.assertTrue(body.has_status(self.dash_status))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.attack(body, heavy))
            if measure:
                atomic_json(Path('trigger.json'), dict(
                    requested_units=30, actual_units=30, seed=self.audit_spec['seed'], candidates=1,
                    verified_components=['OrcaShellMovement'], samples_wall_cpu_ms=[elapsed],
                    selection='海螺炮弹实际直线移动含两个路径伤害结算', choice=action))
            return dict(casualty=first.unit_id, broad_hp=heavy.current_hp, untouched_lure=3,
                        logs=world.logs[before:])

        manual = settle(board, winner, measure=False)
        restored = self.restore()
        selected, _ = ai.choose_turn_bundle_action(restored, restored.current_turn_bundle_units(), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=winner, control=manual, standard_choice=selected))
        observed = settle(restored, selected, measure=True)
        self.assertEqual({key: value for key, value in observed.items() if key != 'logs'},
                         {key: value for key, value in manual.items() if key != 'logs'})
        atomic_json(Path('outcome.json'), dict(manual=winner, control=manual, standard_choice=selected, standard=observed))

    def shell_base_bend_and_straight_attack_and_movement_are_mutually_exclusive(self):
        target = create_hero('bard', 2)
        board, ship = self.ship_board([(target, 4, 4)])
        target.max_health, target.current_hp, target.current_mana, target.base_stats.defense, target.cannot_heal = 8, 8, 0, 1, True
        shell = self.launch(board, ship)
        long = dict(type='move', unit_id=shell.unit_id,
                    path=[core.Position(x, y).to_dict() for x, y in ((2, 3), (3, 4), (4, 5), (4, 6))])
        with self.assertRaises(core.ActionError):
            board.perform_action(long)
        short = dict(long, path=long['path'][:2])
        self.play(board, short)
        self.assertEqual((shell.position, shell.stat('speed'), shell.has_status(self.dash_status)),
                         (core.Position(3, 4), 3, False))
        self.play(board, self.attack(shell, target))
        self.assertEqual((target.current_hp, shell.attacks_used), (7, 1))

        self.advance(board, ship)
        self.play(board, self.attack(shell, target))
        self.assertEqual((target.current_hp, shell.attacks_used, shell.normal_move_actions_used), (6, 1, 0))
        with self.assertRaises(core.ActionError):
            board.perform_action(dict(type='move', unit_id=shell.unit_id, path=[core.Position(3, 5).to_dict()]))
        self.play(board, dict(type='move', unit_id=shell.unit_id,
                              path=[core.Position(3, 5).to_dict(), core.Position(4, 6).to_dict()]))
        self.assertEqual((shell.position, shell.stat('speed')), (core.Position(4, 6), 3))

        self.advance(board, ship)
        self.play(board, self.walk(shell, 4, 5))
        self.assertEqual((shell.stat('speed'), shell.has_status(self.dash_status)), (6, True))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.attack(shell, target))
        self.assertEqual((target.current_hp, shell.attacks_used), (6, 0))
        self.advance(board, ship)
        self.assertEqual((shell.stat('speed'), shell.has_status(self.dash_status)), (3, False))
        self.play(board, self.attack(shell, target))
        self.assertEqual(target.current_hp, 5)

    def shell_pass_through_cannot_silently_spare_a_body_on_a_short_bend(self):
        target = create_hero('bard', 2)
        board, ship = self.ship_board([(target, 3, 2)])
        target.max_health = target.current_hp = 10
        target.current_mana = 0
        shell = self.launch(board, ship)
        bent_path = [core.Position(3, 2), core.Position(4, 3)]
        move = dict(type='move', unit_id=shell.unit_id, path=[cell.to_dict() for cell in bent_path])
        try:
            self.play(board, move)
        except core.ActionError:
            self.assertEqual((shell.position, target.current_hp), (core.Position(2, 2), 10))
            atomic_json(Path('outcome.json'), dict(kind='bent_crossing_rejected', target_hp=target.current_hp))
        else:
            self.assertEqual(shell.position, core.Position(4, 3))
            atomic_json(Path('outcome.json'), dict(kind='bent_crossing_accepted', target_hp=target.current_hp))
            self.assertEqual(target.current_hp, 10 - board.damage_rule.calculate_damage(
            shell.stat('defense'), target.stat('defense')))

    def shell_crossing_is_independently_defended_and_a_real_evasion_leaves_the_crossed_cell(self):
        dodge, shielded, friend = (create_hero(code, side) for code, side in (
            ('excel_r061', 2), ('bard', 2), ('bard', 1)))
        board, ship = self.ship_board([(dodge, 4, 2), (shielded, 6, 2), (friend, 5, 2)])
        dodge.max_health = dodge.current_hp = shielded.max_health = shielded.current_hp = friend.max_health = friend.current_hp = 10
        dodge.current_mana, shielded.current_mana, friend.current_mana = 0.5, 0, 0
        shell = self.launch(board, ship)
        friend.base_stats.defense = 7
        shielded.shields = 1
        shell.add_status(StatModifierStatus('守值见证', defense_delta=2, duration=1), source=ship)
        self.assertEqual((shell.stat('defense'), shielded.total_shields()), (7, 1))
        board.perform_action(self.walk(shell, 8, 2))
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual((pending.queued_action.payload['effect_code'], pending.current_unit_id()),
                         ('orca_shell_crossing', dodge.unit_id))
        self.assertEqual((shell.position, pending.queued_action.target_cells, pending.queued_action.target_unit_ids),
                         (core.Position(8, 2), [core.Position(4, 2)], [dodge.unit_id]))
        self.play(board, dict(type='chain_react', unit_id=dodge.unit_id, action_code='evasion', x=4, y=3))
        atomic_json(Path('outcome.json'), dict(dodge_hp=dodge.current_hp, dodge_pos=dodge.position.to_dict(),
                    friend_hp=friend.current_hp, shield_hp=shielded.current_hp, shield=shielded.total_shields()))
        self.assertEqual((shielded.current_hp, shielded.total_shields(), friend.current_hp), (10, 0, 9.5))
        self.assertEqual((dodge.position, dodge.current_mana, dodge.current_hp), (core.Position(4, 3), 0, 10))

    def ordinary_water_fish_walks_four_and_attacks_at_three(self):
        target = create_hero('bard', 2)
        board, ship = self.ship_board([(target, 9, 2)])
        target.max_health, target.current_hp, target.current_mana, target.base_stats.defense = 4, 4, 0, 1
        fish = self.launch(board, ship, 'orca_water_fish')
        self.assertEqual(tuple(fish.stat(stat) for stat in ('attack', 'defense', 'speed', 'attack_range')), (3, 4, 4, 3))
        self.assertFalse(fish.skill_map())
        attack = self.attack(fish, target)
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.walk(fish, 7, 2))
        self.play(board, self.walk(fish, 6, 2))
        self.assertEqual((fish.position, board.distance_between_units(fish, target)), (core.Position(6, 2), 3))
        self.play(board, attack)
        self.assertEqual((target.current_hp, fish.attacks_used, fish.normal_move_actions_used), (3, 1, 1))

    def shell_reentering_the_same_square_hits_twice_during_one_real_move(self):
        target = create_hero('bard', 2)
        board, ship = self.ship_board([(target, 3, 2)])
        target.max_health = target.current_hp = 13
        shell = self.launch(board, ship)
        shell.add_status(StatModifierStatus('移速见证', speed_delta=1, duration=1), source=ship)
        target.current_mana = 2
        route = [core.Position(x, y).to_dict() for x, y in ((3, 2), (3, 3), (3, 2), (4, 3))]
        board.perform_action(dict(type='move', unit_id=shell.unit_id, path=route))

        for index, hp in enumerate((13, 12)):
            pending = board.pending_chain
            self.assertIsNotNone(pending)
            queued = pending.queued_action
            self.assertEqual((shell.position, shell.normal_move_actions_used, target.current_hp),
                             (core.Position(4, 3), 1, hp))
            self.assertEqual((queued.payload['effect_code'], queued.payload['segment_index'],
                              queued.payload['segment_count'], queued.target_unit_ids, queued.target_cells),
                             ('orca_shell_crossing', index, 2, [target.unit_id], [core.Position(3, 2)]))
            while board.pending_chain is pending:
                board.perform_action(dict(type='chain_skip'))
        self.assertIsNone(board.pending_chain)
        self.assertEqual((target.current_hp, shell.stat('speed'), shell.has_status(self.dash_status)), (11, 4, False))
