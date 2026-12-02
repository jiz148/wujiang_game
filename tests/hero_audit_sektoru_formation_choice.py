"""R193's full Standard choices in a real two-step formation."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SektoruFormationChoice(MirrorCommonAudit):
    def standard_formation_places_a_foe_in_afterimage_and_keeps_the_ally_clear(self):
        owner, donor, shadow, ally, foe = (create_hero(code, side) for code, side in (
            ('excel_r193', 1), ('excel_r195', 1), ('excel_r306', 2),
            ('elite_soldier', 1), ('elite_soldier', 2)))
        initial, centre, danger, safe = (core.Position(x, y) for x, y in ((3, 6), (7, 6), (8, 6), (7, 7)))
        board = self.make_board([(owner, initial.x, initial.y), (donor, centre.x, centre.y), (shadow, 9, 6),
                                 (ally, 3, 8), (foe, 12, 7)], (shadow, donor, owner, foe, ally))
        shadow.current_mana = 0.5
        self.play(board, self.skill(shadow, 'afterimage', **danger.to_dict()))
        self.assertTrue(any(effect.name == '残影' and effect.position == danger for effect in board.field_effects))
        self.advance(board, donor)
        for target in (ally, foe):
            target.current_hp, target.base_stats.defense, target.current_mana = 0.25, 2, 0
        for unit in board.all_units():
            if unit not in (owner, ally, foe):
                unit.standable_terrain = True
        board.blocked_cells.update((x, y) for x in range(6, 9) for y in range(5, 8)
                                   if core.Position(x, y) not in (centre, danger, safe))
        gale = self.skill(donor, 'gladiator_gale', choice_code=f'swap:{owner.unit_id}',
                          cells=[dict(x=7, y=y) for y in range(5, 0, -1)])
        board.perform_action(gale)
        while board.pending_chain is not None and board.pending_damage_choice is None:
            board.perform_action({'type': 'chain_skip'})
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('formation', owner.unit_id))
        self.assertEqual(owner.position, initial)
        self.save_board(board, owner, '30单位，真实暴风触发两次布阵，敌人和盟友都可被移到有残影的格或安全格。')

        def option(unit, cell):
            return f'{unit.unit_id}@{cell.x},{cell.y}'

        def respond(world, target):
            world.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=target))

        self.assertCountEqual(prompt['options'], [option(unit, cell) for unit in (ally, foe) for cell in (danger, safe)])
        rejected = self.restore()
        with self.assertRaises(core.ActionError):
            respond(rejected, 'decline')
        self.assertEqual(rejected.pending_damage_choice['kind'], 'formation')

        def finish(world):
            self.assertIsNone(world.pending_damage_choice)
            src = world.get_unit(owner.unit_id)
            self.assertEqual(src.position, centre)
            friendly = world.units.get(ally.unit_id)
            return dict(owner=src.position.to_dict(), foe_defeated=foe.unit_id not in world.units,
                        ally_hp=friendly.current_hp if friendly else 0,
                        ally_cell=friendly.position.to_dict() if friendly else None)

        respond(board, option(foe, danger))
        self.assertEqual(board.pending_damage_choice['action_name'], '剑斗布阵第2位')
        self.assertEqual(board.get_unit(owner.unit_id).position, initial)
        self.assertNotIn(option(foe, safe), board.pending_damage_choice['options'])
        respond(board, option(ally, safe))
        manual = finish(board)
        self.assertEqual((manual['foe_defeated'], manual['ally_hp'], manual['ally_cell']), (True, 0.25, safe.to_dict()))

        worse = self.restore()
        respond(worse, option(ally, danger))
        respond(worse, option(foe, safe))
        losing = finish(worse)
        self.assertEqual((losing['foe_defeated'], losing['ally_hp']), (False, 0))

        live = self.restore()
        samples, choices, counts = [], [], []
        for _ in range(2):
            counts.append(len(live.pending_damage_choice['options']))
            wall, cpu = perf_counter(), process_time()
            choice = ai.choose_damage_choice_action(live)
            samples.append(((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000))
            choices.append(choice)
            live.perform_action(choice)
        actual = finish(live)
        atomic_json(Path('outcome.json'), dict(manual=manual, unsafe=losing, actual=actual, standard_choices=choices))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30,
                    candidates=counts[0], second_candidates=counts[1], seed=self.audit_spec['seed'],
                    choice=choices[0], second_choice=choices[1], samples_wall_cpu_ms=samples[:1],
                    selection_wall_cpu_ms=samples[1], verified_components=['SektoruMovedByAllyTrait'],
                    selection='两次真实布阵分别选择敌方危险格和己方安全格'))
        self.assertEqual(actual, manual)
