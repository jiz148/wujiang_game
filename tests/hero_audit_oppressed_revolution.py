"""R171 formal Revolution cadence, placement choice and repair of a split body."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class OppressedRevolutionAudit(MirrorCommonAudit):
    @staticmethod
    def choose_cell(actor, x, y):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=f'{x},{y}')

    @staticmethod
    def attack(actor, enemy, origin, destination):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=enemy.unit_id,
                    cell_origin_offset=list(origin), x=destination[0], y=destination[1])

    def expect_owner_growth(self, board, actor):
        self.assertIsNotNone(board.pending_damage_choice)
        prompt = board.pending_damage_choice
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('required_placement', actor.unit_id))
        self.assertEqual(prompt['action_name'], '革命军：选择增加一格身体')
        return prompt['options']

    def finish_growth(self, board, actor, choice):
        board.perform_action(choice)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIs(board.current_turn_unit(), actor)

    def revolution_opens_once_and_standard_grows_into_attack_range_on_the_owner_turn(self):
        actor, ally, enemy = [create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('elite_soldier', 1), ('elite_soldier', 2))]
        field = self.make_board([(actor, 5, 5), (ally, 4, 5), (enemy, 8, 5)], (actor, ally, enemy))
        enemy.base_stats.defense = 6
        enemy.current_mana = 0
        actor.cannot_move = True
        activate = self.skill(actor, 'revolutionary_army')
        self.save_board(field, actor, '零魔且当前不能普通移动；革命军到本人轮才能扩张，东侧新格将敌纳入普攻范')

        def reach_prompt(board, action):
            people = board.get_unit(actor.unit_id)
            self.play(board, action)
            self.assertEqual((people.current_hp, people.current_mana, board.unit_cells(people)),
                             (1, 0, [core.Position(5, 5)]))
            self.assertTrue(people.has_status('革命军成长'))
            self.assertEqual(people.get_skill('revolutionary_army').uses_this_battle, 1)
            with self.assertRaises(core.ActionError):
                board.perform_action(activate)
            for turn_id in (ally.unit_id, enemy.unit_id):
                board.perform_action({'type': 'end_turn'})
                self.assertIsNone(board.pending_damage_choice)
                self.assertEqual((board.current_turn_unit().unit_id, len(board.unit_cells(people))), (turn_id, 1))
            board.perform_action({'type': 'end_turn'})
            self.assertCountEqual(self.expect_owner_growth(board, people), ('5,4', '5,6', '6,5'))
            with self.assertRaises(core.ActionError):
                board.perform_action(self.choose_cell(people, 6, 6))
            with self.assertRaises(core.ActionError):
                board.perform_action(dict(type='damage_choice', unit_id=people.unit_id, target_unit_id='decline'))
            self.assertEqual(len(board.unit_cells(people)), 1)
            return people

        manual_actor = reach_prompt(field, activate)
        manual_growth = self.choose_cell(manual_actor, 5, 6)
        self.finish_growth(field, manual_actor, manual_growth)
        self.assertCountEqual(field.unit_cells(manual_actor), [core.Position(5, 5), core.Position(5, 6)])
        self.assertEqual((manual_actor.current_hp, manual_actor.max_health), (2, 2))
        with self.assertRaises(core.ActionError):
            field.perform_action(self.attack(manual_actor, enemy, (0, 1), (8, 5)))

        standard = self.restore()
        cast, _ = ai.choose_turn_bundle_action(standard, list(standard.current_turn_bundle_units()), 'standard')
        atomic_json(Path('outcome.json'), dict(manual=activate, standard=cast, manual_growth=manual_growth))
        self.assertEqual(cast.get('skill_code'), 'revolutionary_army')
        standard_actor = reach_prompt(standard, cast)
        candidates = len(self.expect_owner_growth(standard, standard_actor))
        wall, cpu = perf_counter(), process_time()
        growth = ai.choose_damage_choice_action(standard)
        self.finish_growth(standard, standard_actor, growth)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertEqual(growth, self.choose_cell(standard_actor, 6, 5))
        self.assertCountEqual(standard.unit_cells(standard_actor), [core.Position(5, 5), core.Position(6, 5)])
        self.assertEqual((standard_actor.current_hp, standard_actor.max_health), (2, 2))
        victim = standard.get_unit(enemy.unit_id)
        self.play(standard, self.attack(standard_actor, victim, (1, 0), (8, 5)))
        self.assertLess(victim.current_hp, 1)

        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(standard.all_units()),
                    seed=self.audit_spec['seed'], candidates=candidates, choice=growth,
                    verified_components=['RevolutionaryGrowthStatus'], samples_wall_cpu_ms=[sample],
                    selection='真实本人轮必选成长落格，标准AI选格及正式落位'))
        atomic_json(Path('outcome.json'), dict(manual=activate, standard=cast, manual_growth=manual_growth,
                    standard_growth=growth, enemy_after_attack=victim.current_hp))

    def blocked_growth_resumes_on_a_later_owner_turn_when_a_neighbour_moves(self):
        actor, ally, enemy = [create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('elite_soldier', 1), ('elite_soldier', 2))]
        board = self.make_board([(actor, 0, 0), (ally, 1, 0), (enemy, 11, 0)], (actor, ally, enemy))
        board.blocked_cells.add((0, 1))
        self.play(board, self.skill(actor, 'revolutionary_army'))
        for turn in (ally, enemy, actor):
            board.perform_action({'type': 'end_turn'})
            self.assertIsNone(board.pending_damage_choice)
            self.assertIs(board.current_turn_unit(), turn)
            self.assertEqual(board.unit_cells(actor), [core.Position(0, 0)])
        self.assertTrue(actor.has_status('革命军成长'))
        board.perform_action({'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), ally)
        self.play(board, dict(type='move', unit_id=ally.unit_id, x=2, y=0))
        self.assertEqual(ally.position, core.Position(2, 0))
        self.assertEqual(len(board.unit_cells(actor)), 1)
        board.perform_action({'type': 'end_turn'})
        self.assertIsNone(board.pending_damage_choice)
        self.assertIs(board.current_turn_unit(), enemy)
        board.perform_action({'type': 'end_turn'})
        self.assertEqual(self.expect_owner_growth(board, actor), ['1,0'])
        self.finish_growth(board, actor, self.choose_cell(actor, 1, 0))
        self.assertCountEqual(board.unit_cells(actor), [core.Position(0, 0), core.Position(1, 0)])
        self.assertEqual(actor.current_hp, 2)
        atomic_json(Path('outcome.json'), dict(skipped_growth_without_space=True, opened_by=ally.unit_id,
                    later_growth=dict(x=1, y=0), body_hp=actor.current_hp))

    def formal_growth_can_restore_a_cell_broken_by_an_enemy(self):
        actor, enemy = create_hero('excel_r171', 1), create_hero('elite_soldier', 2)
        board = self.make_board([(actor, 5, 5), (enemy, 6, 2)], (actor, enemy))
        enemy.base_stats.attack = 8
        self.play(board, self.skill(actor, 'revolutionary_army'))

        for x in (6, 7):
            board.perform_action({'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), enemy)
            self.assertIsNone(board.pending_damage_choice)
            board.perform_action({'type': 'end_turn'})
            self.assertIn(f'{x},5', self.expect_owner_growth(board, actor))
            self.finish_growth(board, actor, self.choose_cell(actor, x, 5))
            self.assertEqual(actor.current_hp, x - 4)
        board.perform_action({'type': 'end_turn'})
        self.play(board, dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id, x=6, y=5))
        self.assertCountEqual(board.unit_cells(actor), [core.Position(5, 5), core.Position(7, 5)])
        self.assertEqual((actor.alive, actor.current_hp, actor.max_health), (True, 2, 2))
        board.perform_action({'type': 'end_turn'})
        self.assertIn('6,5', self.expect_owner_growth(board, actor))
        self.finish_growth(board, actor, self.choose_cell(actor, 6, 5))
        self.assertCountEqual(board.unit_cells(actor), [core.Position(x, 5) for x in (5, 6, 7)])
        self.assertEqual((actor.alive, actor.current_hp, actor.max_health), (True, 3, 3))
        atomic_json(Path('outcome.json'), dict(destroyed=dict(x=6, y=5), retained=[dict(x=x, y=5) for x in (5, 7)],
                    reconnected=dict(x=6, y=5), body_hp=actor.current_hp))
