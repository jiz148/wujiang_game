"""R043: compare a manual drill route with production standard-AI choices."""

from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_drill_phases import DrillPhaseAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DrillRoutingAudit(DrillPhaseAudit):
    def standard_drill_uses_two_well_placed_steps_then_a_safer_ambush(self):
        rat, primary, tank, ally = (create_hero(code, side) for code, side in (
            ('excel_r043', 1), ('bard', 2), ('bard', 2), ('bard', 1),
        ))
        pieces = [(rat, 2, 4), (primary, 10, 5), (tank, 10, 7), (ally, 11, 5)]
        for index in range(26):
            background = create_hero('bard', 1 + index % 2)
            pieces.append((background, 1 + index % 13, 13 + index // 13))
        board = self.small_board(pieces, (rat, primary, tank, ally), width=16, height=16)
        open_cells = {core.Position(x, y) for _, x, y in pieces}
        open_cells.update(core.Position(x, 4) for x in range(2, 13))
        open_cells.update(core.Position(2, y) for y in range(5, 10))
        open_cells.update(core.Position(x, y) for x in (9, 10, 11) for y in (5, 6))
        board.blocked_cells.update((x, y) for x in range(16) for y in range(16)
                                   if core.Position(x, y) not in open_cells)
        for unit in (primary, tank, ally):
            unit.base_stats.attack_range = 1
            unit.max_health = unit.current_hp = 2
        primary.base_stats.defense = ally.base_stats.defense = 1
        tank.base_stats.defense = 5
        self.save_board(board, rat, '30单位，两次五格各有只绕远的对照；轮初有脆弱敌将、厚防敌将及友军，靠近后有低威胁与高威胁落点',
                        seed=self.audit_spec['seed'], primary=primary.unit_id, tank=tank.unit_id, ally=ally.unit_id)

        manual_options = ('7,4', '12,4', primary.unit_id, '9,4')
        results = dict(requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
                       manual=[], standard=[])

        def option(world, actor, index, *, standard):
            prompt = self.wait_for_choice(world)
            self.assertIsNotNone(prompt)
            self.assertEqual(prompt['unit_id'], actor.unit_id)
            context = ('drill_burrow', 'drill_burrow', 'drill_assault', 'drill_assault_landing')[index]
            kind = 'required_unit_selection' if index == 2 else 'required_placement'
            self.assertEqual(prompt['kind'], kind)
            self.assertTrue(prompt['choice_context'][context])
            choices = list(prompt['options'])
            self.assertGreaterEqual(len(choices), 2)
            self.assertIn(manual_options[index], choices)
            elapsed = []
            if standard:
                wall, cpu = perf_counter(), process_time()
                action = ai.choose_damage_choice_action(world)
                elapsed.append([(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000])
            else:
                action = self.choice(actor, manual_options[index])
            row = dict(context=context, kind=kind, options=choices, candidate_count=len(choices),
                       selection=action, origin=actor.position.to_dict(), samples_wall_cpu_ms=elapsed)
            results['standard' if standard else 'manual'].append(row)
            atomic_json(Path('outcome.json'), results)
            self.assertEqual(action['type'], 'damage_choice')
            self.assertIn(action['target_unit_id'], choices)
            capture = []
            move = world.move_unit

            def record_path(unit, destination, **kwargs):
                settled = move(unit, destination, **kwargs)
                if unit is actor and 'drill_burrow_step' in settled.tags and not settled.cancelled:
                    capture.append(list(settled.path))
                return settled

            with patch.object(world, 'move_unit', side_effect=record_path):
                world.perform_action(action)
            if context == 'drill_burrow':
                self.assertTrue(capture)
                path = capture[-1]
                self.assertEqual(len(path), 6)
                self.assertTrue(all(start.distance_to(end) == 1 for start, end in zip(path, path[1:])))
                self.assertEqual(path[-1], actor.position)
                row['route'] = [cell.to_dict() for cell in path]
            if index == 3:
                self.settle(world)
            row['position_after'] = actor.position.to_dict()
            return row

        def replay(world, *, standard):
            actor, exposed, durable, friend = (world.get_unit(unit.unit_id) for unit in (rat, primary, tank, ally))
            self.assertEqual(len(world.all_units()), 30)
            self.start_burrow(world, actor)
            for index, bad_option in enumerate(('2,9', '2,4')):
                world.perform_action(dict(type='end_turn', unit_id=actor.unit_id))
                row = option(world, actor, index, standard=standard)
                self.assertIn(bad_option, row['options'])
                for enemy in (exposed, durable):
                    self.assertLessEqual(world.distance_between_units(actor, enemy), 3)
                for unit in (exposed, durable, friend):
                    self.assertIs(world.current_turn_unit(), unit)
                    world.perform_action(dict(type='end_turn'))
            target = option(world, actor, 2, standard=standard)
            self.assertCountEqual(target['options'], [exposed.unit_id, durable.unit_id, friend.unit_id])
            self.assertEqual(target['selection']['target_unit_id'], exposed.unit_id)
            landing = option(world, actor, 3, standard=standard)
            self.assertIn('10,6', landing['options'])
            self.assertEqual(world.distance_between_units(actor, exposed), 1)
            self.assertGreater(world.distance_between_units(actor, durable), durable.targeting_range())
            self.assertEqual((exposed.current_hp, durable.current_hp, friend.current_hp), (1, 2, 2))
            self.assertFalse(actor.has_status(self.status_name))
            results['standard_final' if standard else 'manual_final'] = {
                'position': actor.position.to_dict(), 'hp': [exposed.current_hp, durable.current_hp, friend.current_hp],
                'alive_units': len(world.all_units()),
            }
            atomic_json(Path('outcome.json'), results)

        replay(board, standard=False)
        replay(self.restore(), standard=True)
