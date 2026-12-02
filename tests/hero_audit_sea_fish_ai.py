"""The full standard planner commands real R176 summoned fish."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_sea_fish import SeaFishAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SeaFishAIAudit(SeaFishAudit):
    def command_board(self, fish_points, enemy_x, enemy_hp):
        owner, enemy = create_hero('excel_r176', 1), create_hero('bard', 2)
        board = self.make_board([(owner, 5, 5), (enemy, enemy_x, 5)], (owner, enemy))
        owner.current_mana = len(fish_points) - 1
        owner.cannot_move = owner.cannot_attack = True
        owner.get_skill('atlantis').uses_this_battle = 1
        owner.get_skill('water_dragon_bomb').uses_this_battle = 1
        enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = enemy_hp, 0, 3
        for index, (x, y) in enumerate(fish_points, 1):
            background = next(unit for unit in board.all_units() if unit.position == core.Position(index, 12))
            board.remove_unit(background)
            self.play(board, self.cast_fish(owner, x, y))
        fish = self.fish_at(board, core.Position(*fish_points[0]))
        self.assertFalse(fish.can_take_turn_actions(board))
        self.advance(board, owner)
        self.assertTrue(fish.can_take_turn_actions(board))
        self.assertEqual(len(board.all_units()), 30)
        return board, owner, fish, enemy

    def standard_candidate(self, board, unit):
        reports = []
        wall, cpu = perf_counter(), process_time()
        with prediction_observer(reports.append):
            choice, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        rows = [row for report in reports for row in report['candidates'] if row['actor'] == unit.unit_id]
        self.assertTrue(rows)
        candidates = len(rows[-1]['actions']) + len(rows[-1]['moves'])
        self.assertGreater(candidates, 0)
        return choice, candidates, elapsed

    def standard_moves_the_summoned_fish_then_attacks_at_range(self):
        board, owner, fish, enemy = self.command_board(((6, 5),), 9, 1)
        owner.current_mana = 0
        board.blocked_cells.update((x, y) for x in range(5, 10) for y in (4, 6))
        board.blocked_cells.add((8, 5))
        self.assertFalse(board.attack_target_allowed(fish, enemy)[0])
        self.save_board(board, owner, '实召海刺鱼到下一海皇轮，走廊东进才可实际攻击', acting_fish=fish.unit_id)

        move = dict(type='move', unit_id=fish.unit_id, x=7, y=5)
        attack = self.attack(fish, enemy)
        self.play(board, move)
        self.play(board, attack)
        self.assertEqual((enemy.current_hp, fish.normal_move_actions_used, fish.attacks_used), (0.5, 1, 1))
        manual = dict(move=move, attack=attack, enemy_hp=enemy.current_hp)

        world = self.restore()
        child, target = (world.get_unit(unit.unit_id) for unit in (fish, enemy))
        actual_units = len(world.all_units())
        expected_actions = (('move', None), ('attack', target.unit_id))
        observations = []
        for expected_type, target_id in expected_actions:
            action, count, selection = self.standard_candidate(world, child)
            observation = dict(action=action, candidates=count, selection_wall_cpu_ms=selection)
            observations.append(observation)
            atomic_json(Path('outcome.json'), dict(manual=manual, standard=observations))
            self.assertEqual((action.get('type'), action.get('unit_id')), (expected_type, child.unit_id))
            if target_id is not None:
                self.assertEqual(action.get('target_unit_id'), target_id)
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            observation['resolution_wall_cpu_ms'] = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]

        self.assertEqual((child.position, world.distance_between_units(child, target)), (core.Position(7, 5), 2))
        self.assertEqual((target.current_hp, child.normal_move_actions_used, child.attacks_used), (0.5, 1, 1))
        self.assertEqual(world.get_unit(owner.unit_id).attacks_used, 0)
        actions = [row['action'] for row in observations]
        resolution = [sum(row['resolution_wall_cpu_ms'][i] for row in observations) for i in (0, 1)]
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], candidates=sum(row['candidates'] for row in observations),
                    verified_components=['SeaSpineFish'], selection='下一海皇轮用海刺鱼正式移动并普攻',
                    choice=actions, samples_wall_cpu_ms=[resolution], actions=observations,
                    actor_id=owner.unit_id, fish_id=child.unit_id, target_id=target.unit_id))
        atomic_json(Path('outcome.json'), dict(manual=manual, standard=observations, child_id=child.unit_id,
                    position=child.position.to_dict(), standard_enemy_hp=target.current_hp))

    def standard_uses_an_existing_fish_instead_of_adding_a_fourth(self):
        board, owner, fish, enemy = self.command_board(((6, 5), (4, 5), (5, 4)), 8, 0.25)
        paid_summon = self.cast_fish(owner, 5, 6)
        self.assertEqual((owner.current_mana, owner.get_skill(self.fish_code).free_wait), (1, 1))
        self.save_board(board, owner, '三条真实旧鱼；可用1魔再召，东边旧鱼可范2直接击破残血', acting_fish=fish.unit_id)

        self.play(board, paid_summon)
        self.assertEqual(owner.current_mana, 0)
        self.assertIn(enemy.unit_id, board.units)
        self.assertEqual(self.fish_at(board, core.Position(5, 6)).summoner_id, owner.unit_id)
        world = self.restore()
        child = world.get_unit(fish.unit_id)
        chosen, candidates, elapsed = self.standard_candidate(world, child)
        atomic_json(Path('outcome.json'), dict(manual_paid=paid_summon, standard_choice=chosen, candidates=candidates,
                    choice_wall_cpu_ms=elapsed))
        self.assertEqual((chosen.get('type'), chosen.get('unit_id'), chosen.get('target_unit_id')),
                         ('attack', child.unit_id, enemy.unit_id))
        self.play(world, chosen)
        self.assertNotIn(enemy.unit_id, world.units)
        self.assertEqual(world.get_unit(owner.unit_id).current_mana, 1)
        self.assertEqual(sum(unit.hero_code == self.fish_code for unit in world.all_units()), 3)
        atomic_json(Path('outcome.json'), dict(manual_paid=paid_summon, standard_choice=chosen, remaining_mana=1,
                    defeated=enemy.unit_id, surviving_fish=3, candidates=candidates, choice_wall_cpu_ms=elapsed))
