"""R207 actual passive aftershock danger and close double ordinary attack."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_kamp_choices import KampChoices, Position, create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tools.ai_stress import atomic_json


class KampAftershockChoices(KampChoices):
    def standard_moves_one_cell_before_attacking_so_aftershock_cannot_kill_ally(self):
        owner = create_hero('excel_r207', 1)
        fragile, enemy = create_hero('bard', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (fragile, 5, 8), (enemy, 9, 1)], (owner, enemy, fragile))
        owner.current_mana = 1
        fragile.max_health, fragile.current_hp, fragile.current_mana = 8, 0.5, 0
        enemy.max_health, enemy.current_hp, enemy.current_mana = 8, 6, 2
        start, refuge = Position(5, 5), Position(6, 4)
        adjacent = set(board.neighbors(start)) | set(board.neighbors(refuge))
        leap_landings = {cell for cell in board.cells_within_distance(owner, 3) if start.distance_to(cell) == 3}
        closed = (adjacent | leap_landings) - {start, refuge, fragile.position}
        # The only ordinary exit remains open. Exactly-three leap landings
        # cannot offer an alternative that spends the casting mana.
        board.blocked_cells.update((cell.x, cell.y) for cell in closed)
        self.assertEqual(board.reachable_positions(owner, max_distance=4), [refuge])
        hand = self.move(owner, refuge.x, refuge.y)
        action = self.skill(owner, 'kamp_chain_lightning', target_unit_ids=[enemy.unit_id])
        self.assertTrue(owner.get_skill('kamp_chain_lightning').can_use(board, owner, action)[0])
        self.save_board(board, owner, '原地释放会被本人的固定余波伤害击破残血友军；真实走一步后仍可链敌，友军移出余波。')

        unsafe = self.restore()
        self.play(unsafe, action)
        self.assertNotIn(fragile.unit_id, unsafe.units)
        self.assertEqual(unsafe.get_unit(enemy.unit_id).current_hp, 2)

        def finish(world, command):
            source, foe, friend = (world.get_unit(unit.unit_id) for unit in (owner, enemy, fragile))
            self.assertEqual((command.get('type'), command.get('unit_id')), ('move', source.unit_id))
            self.play(world, command)
            self.assertEqual((source.position, source.current_mana, friend.current_hp), (refuge, 1, 0.5))
            self.assertTrue(source.get_skill('kamp_chain_lightning').can_use(world, source, action)[0])
            self.play(world, action)
            self.assertEqual((friend.current_hp, foe.current_hp, foe.current_mana, source.current_mana),
                             (0.5, 1.5, 0, 2))
            return dict(ally_saved=True, stronger_chain_landed=True, retained_mana_by_ordinary_move=True)

        self.compare_active(board, hand, finish, direct_chain_defeats_ally=True)

    def standard_close_ordinary_attacks_twice_but_aftershock_once(self):
        owner = create_hero('excel_r207', 1)
        near, far, inside, outside = (create_hero('bard', side) for side in (2, 2, 1, 1))
        board = self.board([(owner, 5, 5), (near, 6, 5), (far, 9, 5), (inside, 5, 8), (outside, 5, 9)],
                           (owner, near, far, inside, outside))
        owner.current_mana, owner.cannot_move = 0, True
        near.base_stats.defense, far.base_stats.defense = 4, 8
        for unit in (near, far, inside, outside):
            unit.current_mana = 0
            unit.current_hp = unit.max_health = 8
        hand, foil = self.strike(owner, near), self.strike(owner, far)
        self.save_board(board, owner, '近敌受两次攻4守4普通伤害，并受一次余波。边界3格友军失1/2，4格友军无伤。')

        ranged = self.restore()
        self.play(ranged, foil)
        self.assertEqual((ranged.get_unit(far.unit_id).current_hp, ranged.get_unit(near.unit_id).current_hp,
                          ranged.get_unit(inside.unit_id).current_hp), (7.9688, 7.5, 7.5))

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((command.get('type'), command.get('target_unit_id')), ('attack', near.unit_id))
            wall, cpu = perf_counter(), process_time()
            self.play(world, command)
            sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            hp = [world.get_unit(unit.unit_id).current_hp for unit in (near, far, inside, outside)]
            self.assertEqual((hp, source.attacks_used), ([6.5, 8, 7.5, 8], 1))
            return dict(near_far_inner_outer_hp=hp, one_attack_spent=True,
                        distinct_real_double_and_single_aftershock=True), sample

        expected, _ = finish(board, hand)
        trial = self.restore()
        records = []
        with prediction_observer(records.append):
            chosen = self.choose(trial)
        entries = [row['actions'] for report in records for row in report['candidates'] if row['actor'] == owner.unit_id]
        accepted = entries[-1] if entries else []
        self.evidence(manual=hand, manual_result=expected, ranged_foil=foil, standard=chosen, candidates=accepted)
        actual, duration = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, ranged_foil=foil, standard=chosen, standard_result=actual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=sum(item['payload'].get('type') == 'attack' for item in accepted),
                    choice=chosen, samples_wall_cpu_ms=[duration],
                    verified_components=['KampMeleeDouble', 'KampAftershock'],
                    selection='正式贴身普攻继续命中同一敌人并且只触发一次余波'))
