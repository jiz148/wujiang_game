"""SEM-R043-02 C: actual repeated-cell drill routes and no-route settlement."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_drill_phases import DrillPhaseAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DrillPathWitness(core.Trait):
    def __init__(self):
        super().__init__('钢钻甲实际钻行路线见证')
        self.paths = []

    def on_unit_moved(self, battle, ctx):
        if ctx.unit is self.owner and 'drill_burrow_step' in ctx.tags and not ctx.cancelled:
            self.paths.append([(cell.x, cell.y) for cell in ctx.path])


class DrillRepeatAudit(DrillPhaseAudit):
    def corridor(self, *, origin=(1, 2), extra_cells=(), target=(6, 6), pressure=False):
        rat, enemy = create_hero('excel_r043', 1), create_hero('bard', 2)
        pieces = [(rat, *origin), (enemy, *target)]
        width = height = 16 if pressure else 7
        if pressure:
            pieces += [(create_hero('bard', 1 + index % 2), 1 + index % 14, 13 + index // 14)
                       for index in range(28)]
        board = self.small_board(pieces, (rat, enemy), width=width, height=height)
        allowed = {(x, y) for _, x, y in pieces} | set(extra_cells)
        board.blocked_cells.update((x, y) for x in range(width) for y in range(height)
                                   if (x, y) not in allowed)
        enemy.base_stats.attack_range = 1
        rat.traits.append(DrillPathWitness().bind(rat))
        return board, rat, enemy

    @staticmethod
    def paths(rat):
        return list(next(trait for trait in rat.traits if isinstance(trait, DrillPathWitness)).paths)

    def assert_ended_burrow_turn(self, board, rat, enemy, count):
        self.assertIs(board.current_turn_unit(), enemy)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIsNone(board.pending_chain)
        self.assertEqual(rat.get_status(self.status_name).turns_ended, count)
        self.assertTrue(rat.magic_immunity and rat.physical_immunity)
        self.assertEqual((rat.normal_move_actions_used, rat.normal_move_steps_used), (0, 0))

    def assert_third_turn_ends_burrow_without_eligible_target(self, board, rat, enemy):
        self.assertIs(board.current_turn_unit(), rat)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIsNone(board.pending_chain)
        self.assertFalse(rat.has_status(self.status_name) or rat.magic_immunity or rat.physical_immunity)
        self.assertEqual((rat.attacks_used, enemy.current_hp), (0, enemy.max_health))

    def two_cell_corridor_resolves_five_actual_repeated_steps_each_turn(self):
        board, rat, enemy = self.corridor(extra_cells=((2, 2),))
        action = self.start_burrow(board, rat)
        record = dict(cast=action, owner_turns=[])
        for count, origin_x, target_x in ((1, 1, 2), (2, 2, 1)):
            self.assertIs(board.current_turn_unit(), rat)
            origin = core.Position(origin_x, 2)
            self.assertEqual(rat.position, origin)
            board.perform_action(dict(type='end_turn'))
            prompt = board.pending_damage_choice
            row = dict(owner_turn=count, origin=origin.to_dict(), prompt=prompt,
                       paths_before_choice=self.paths(rat))
            record['owner_turns'].append(row)
            atomic_json(Path('outcome.json'), record)
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_placement', rat.unit_id))
            self.assertTrue(prompt['choice_context']['drill_burrow'])
            good = f'{target_x},2'
            self.assertEqual(list(prompt['options']), [good])
            self.assertEqual(rat.get_status(self.status_name).turns_ended, count - 1)
            self.assertEqual(len(self.paths(rat)), count - 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(self.choice(rat, '3,2'))
            self.assertEqual(rat.position, origin)
            move = self.choice(rat, good)
            board.perform_action(move)
            row.update(action=move, position=rat.position.to_dict(), actual_paths=self.paths(rat),
                       turns_ended=rat.get_status(self.status_name).turns_ended)
            atomic_json(Path('outcome.json'), record)
            self.assertEqual(rat.position, core.Position(target_x, 2))
            self.assertEqual(len(self.paths(rat)), count)
            self.assertEqual(self.paths(rat)[-1], [(origin_x, 2), (target_x, 2)] * 3)
            self.assert_ended_burrow_turn(board, rat, enemy, count)
            board.perform_action(dict(type='end_turn'))
        self.assert_third_turn_ends_burrow_without_eligible_target(board, rat, enemy)
        record['third_turn'] = dict(position=rat.position.to_dict(), enemy_hp=enemy.current_hp,
                                    physical_immunity=rat.physical_immunity, magic_immunity=rat.magic_immunity)
        atomic_json(Path('outcome.json'), record)

    def no_legal_first_step_stays_put_and_advances_burrow_duration(self):
        board, rat, enemy = self.corridor(extra_cells=((3, 2),))
        origin, isolated = rat.position, core.Position(3, 2)
        self.assertTrue(board.can_place_unit(rat, isolated, ignore=rat, mover=rat))
        self.assertTrue(all((cell.x, cell.y) in board.blocked_cells for cell in board.neighbors(origin)))
        action = self.start_burrow(board, rat)
        record = dict(cast=action, isolated_cell=isolated.to_dict(), owner_turns=[])
        for count in (1, 2):
            self.assertIs(board.current_turn_unit(), rat)
            board.perform_action(dict(type='end_turn'))
            record['owner_turns'].append(dict(count=rat.get_status(self.status_name).turns_ended,
                position=rat.position.to_dict(), actual_paths=self.paths(rat),
                pending_choice=board.pending_damage_choice, physical_immunity=rat.physical_immunity,
                magic_immunity=rat.magic_immunity))
            atomic_json(Path('outcome.json'), record)
            self.assert_ended_burrow_turn(board, rat, enemy, count)
            self.assertEqual(rat.position, origin)
            self.assertEqual(self.paths(rat), [])
            board.perform_action(dict(type='end_turn'))
        self.assert_third_turn_ends_burrow_without_eligible_target(board, rat, enemy)
        self.assertEqual(rat.position, origin)
        record['third_turn'] = dict(position=rat.position.to_dict(), enemy_hp=enemy.current_hp,
                                    physical_immunity=rat.physical_immunity, magic_immunity=rat.magic_immunity)
        atomic_json(Path('outcome.json'), record)

    def five_actual_steps_can_return_to_the_starting_cell(self):
        board, rat, enemy = self.corridor(extra_cells=((2, 2), (2, 3)))
        origin = rat.position
        self.start_burrow(board, rat)
        board.perform_action({'type': 'end_turn'})
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertIn('1,2', prompt['options'])
        action = self.choice(rat, '1,2')
        board.perform_action(action)
        self.assert_ended_burrow_turn(board, rat, enemy, 1)
        self.assertEqual(len(self.paths(rat)), 1)
        path = self.paths(rat)[0]
        atomic_json(Path('outcome.json'), dict(choice=action, actual_path=path, position=rat.position.to_dict()))
        self.assertEqual((rat.position, len(path), path[0], path[-1]), (origin, 6, (1, 2), (1, 2)))
        self.assertEqual(set(path), {(1, 2), (2, 2), (2, 3)})

    def standard_landing_uses_one_of_two_exact_routes_to_close_assault_range(self):
        board, rat, enemy = self.corridor(origin=(2, 2), extra_cells=((1, 2), (3, 2)),
                                         target=(6, 2), pressure=True)
        self.start_burrow(board, rat)
        self.save_board(board, rat, '30单位，三格地道两端均能恰走五步；右端使敌将在三格突袭范内',
                        seed=self.audit_spec['seed'], target=enemy.unit_id)
        records = dict(requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'])
        for name, world, manual in (('manual_near', board, '3,2'),
                                    ('manual_far', self.restore(), '1,2'),
                                    ('standard', self.restore(), None)):
            actor, target = world.get_unit(rat.unit_id), world.get_unit(enemy.unit_id)
            world.perform_action(dict(type='end_turn'))
            prompt = world.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertTrue(prompt['choice_context']['drill_burrow'])
            choices = list(prompt['options'])
            samples = []
            if manual is None:
                wall, cpu = perf_counter(), process_time()
                action = ai.choose_damage_choice_action(world)
                samples.append([(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000])
            else:
                action = self.choice(actor, manual)
            row = dict(options=choices, candidate_count=len(choices), selection=action,
                       samples_wall_cpu_ms=samples)
            records[name] = row
            atomic_json(Path('outcome.json'), records)
            self.assertCountEqual(choices, ['1,2', '3,2'])
            self.assertEqual(action['type'], 'damage_choice')
            self.assertEqual(action['target_unit_id'], manual or '3,2')
            world.perform_action(action)
            paths, distance = self.paths(actor), world.distance_between_units(actor, target)
            row.update(position=actor.position.to_dict(), paths=paths, assault_distance=distance)
            atomic_json(Path('outcome.json'), records)
            self.assert_ended_burrow_turn(world, actor, target, 1)
            self.assertEqual(len(paths), 1)
            self.assertEqual(len(paths[0]), 6)
            self.assertLess(len(set(paths[0])), len(paths[0]))
            self.assertEqual(paths[0][0], (2, 2))
            self.assertEqual(paths[0][-1], (actor.position.x, actor.position.y))
            self.assertEqual(distance, 5 if name == 'manual_far' else 3)
