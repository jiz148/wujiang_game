"""R153 form clock and ordinary movement through registered maze terrain."""

import gzip
from pathlib import Path
import time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.wall_ghost import MazeWall
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class WallGhostTerrainAudit(GreatGodChoices):
    @staticmethod
    def spend_free_maze(battle, actor):
        maze = actor.get_skill('wall_ghost_maze')
        maze.sync_turn_scope(battle)
        maze.uses_this_turn = 1
        actor.current_mana = 0

    def form_four_owner_turns(self):
        actor, enemy, ally, second_enemy = (create_hero(code, side) for code, side in
                                            (('excel_r153', 1), ('bard', 2), ('bard', 1), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (enemy, 7, 5), (ally, 3, 6), (second_enemy, 5, 8)],
                                 (actor, enemy, ally, second_enemy))
        actor.max_health = actor.current_hp = 8
        enemy.base_stats.attack = 4
        actor.add_status(StatModifierStatus('既有守备加成', defense_delta=1), source=ally)
        self.assertEqual(actor.stat('defense'), 2)
        self.spend_free_maze(battle, actor)
        actor.attacks_used = actor.attack_actions_per_turn()
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        cast = dict(type='skill', unit_id=actor.unit_id, skill_code='wall_ghost_form')
        incoming = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=actor.unit_id)
        self.save_board(battle, actor, '墙鬼已有额外1守、两敌在近处且本回合免费迷宫额度已用')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())

        baseline = CatChoiceAudit.restore(raw)
        baseline.perform_action({'type': 'end_turn'})
        self.settle(baseline)
        baseline.perform_action(incoming)
        self.settle(baseline)
        baseline_hp = baseline.get_unit(actor.unit_id).current_hp
        self.assertLess(baseline_hp, 8)

        records = dict(baseline_hp=baseline_hp, incoming=incoming)
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            source = trial.get_unit(actor.unit_id)
            choice = cast if mode == 'manual' else ai.choose_turn_bundle_action(
                trial, list(trial.current_turn_bundle_units()), 'standard')[0]
            records[mode] = dict(action=choice, own_end=[], other_end=[])
            atomic_json(Path('outcome.json'), records)
            self.assertEqual(choice.get('skill_code'), cast['skill_code'])
            trial.perform_action(choice)
            self.settle(trial)
            self.assertEqual((source.stat('defense'), source.get_status('墙鬼变身').duration,
                              source.current_mana, source.get_skill('wall_ghost_form').uses_this_battle), (4, 4, 0, 1))
            for remaining in (3, 2, 1, 0):
                self.assertIs(trial.current_turn_unit(), source)
                trial.perform_action({'type': 'end_turn'})
                self.settle(trial)
                status = source.get_status('墙鬼变身')
                records[mode]['own_end'].append(status.duration if status else 0)
                self.assertEqual(records[mode]['own_end'][-1], remaining)
                self.assertEqual(source.stat('defense'), 4 if remaining else 2)
                if remaining == 3:
                    self.assertEqual(trial.current_turn_unit().unit_id, enemy.unit_id)
                    trial.perform_action(incoming)
                    self.settle(trial)
                    self.assertGreater(source.current_hp, baseline_hp)
                    records[mode]['protected_hp'] = source.current_hp
                for unit_id in (enemy.unit_id, ally.unit_id, second_enemy.unit_id):
                    self.assertEqual(trial.current_turn_unit().unit_id, unit_id)
                    trial.perform_action({'type': 'end_turn'})
                    self.settle(trial)
                    status = source.get_status('墙鬼变身')
                    records[mode]['other_end'].append(status.duration if status else 0)
                    self.assertEqual(records[mode]['other_end'][-1], remaining)
            self.assertIs(trial.current_turn_unit(), source)
            with self.assertRaises(core.ActionError):
                trial.perform_action(cast)
            self.assertEqual(source.stat('defense'), 2)
            atomic_json(Path('outcome.json'), records)

    @staticmethod
    def move(actor, *steps):
        return dict(type='move', unit_id=actor.unit_id, path=[dict(x=x, y=y) for x, y in steps])

    def terrain_board(self):
        ghost, ordinary = create_hero('excel_r153', 1), create_hero('bard', 2)
        wall = MazeWall(1)
        wall.summoner_id = ghost.unit_id
        board = self.make_board([(ghost, 5, 5), (ordinary, 6, 4), (wall, 6, 5)], (ghost, ordinary))
        return board, ghost, ordinary

    def formal_terrain_crossing_resets(self):
        battle, ghost, ordinary = self.terrain_board()
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.move(ghost, (6, 5)))
        self.assertEqual((ghost.position, ghost.normal_move_actions_used), (core.Position(5, 5), 0))
        first = self.move(ghost, (6, 5), (7, 5))
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(first)
        self.settle(battle)
        elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual((ghost.position, ghost.normal_move_actions_used, ghost.normal_move_steps_used),
                         (core.Position(7, 5), 0, 0))
        self.assertFalse(ghost.move_used)
        self.assertEqual(ghost.remaining_normal_move_distance(battle), 3)
        second = self.move(ghost, (8, 5), (9, 5), (10, 5))
        battle.perform_action(second)
        self.settle(battle)
        self.assertEqual((ghost.position, ghost.normal_move_actions_used, ghost.normal_move_steps_used),
                         (core.Position(10, 5), 1, 3))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.move(ghost, (11, 5)))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), ordinary)
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.move(ordinary, (6, 5), (6, 6)))
        self.assertEqual(ordinary.position, core.Position(6, 4))
        battle.perform_action(self.move(ordinary, (7, 5), (6, 6)))
        self.settle(battle)
        self.assertEqual(ordinary.position, core.Position(6, 6))

        comparison, ghost, _ = self.terrain_board()
        comparison.perform_action(self.move(ghost, (6, 6), (7, 5)))
        self.settle(comparison)
        self.assertEqual((ghost.position, ghost.normal_move_actions_used, ghost.normal_move_steps_used),
                         (core.Position(7, 5), 1, 2))
        self.assertTrue(ghost.move_used)
        with self.assertRaises(core.ActionError):
            comparison.perform_action(self.move(ghost, (8, 5)))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
            samples_wall_cpu_ms=[elapsed], verified_components=['WallGhostTerrainTrait', 'WallGhostResetTrait'],
            selection='穿越地形的正式普通移动', action=first, followup=second))

    def standard_reuses_terrain_move(self):
        ghost, enemy = create_hero('excel_r153', 1), create_hero('bard', 2)
        upper, lower = create_hero('bard', 1), create_hero('bard', 1)
        wall = MazeWall(1)
        wall.summoner_id = ghost.unit_id
        battle = self.make_board([(ghost, 5, 5), (enemy, 11, 5), (upper, 6, 4),
                                  (wall, 6, 5), (lower, 6, 6)], (ghost, enemy))
        ghost.max_health = ghost.current_hp = 8
        enemy.current_hp = 0.125
        enemy.base_stats.attack = enemy.base_stats.defense = 1
        self.spend_free_maze(battle, ghost)
        ghost.get_skill('wall_ghost_form').uses_this_battle = 1
        self.save_board(battle, ghost, '隔墙六格有残血敌将，首移不足以进普攻范围，穿墙重置后才能追击')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        records = {}
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            actor, target = trial.get_unit(ghost.unit_id), trial.get_unit(enemy.unit_id)
            records[mode] = []
            moves = [self.move(actor, (6, 5), (7, 5), (8, 5)), self.move(actor, (9, 5))]
            for index, manual in enumerate(moves):
                choice = manual if mode == 'manual' else ai.choose_turn_bundle_action(
                    trial, list(trial.current_turn_bundle_units()), 'standard')[0]
                records[mode].append(dict(action=choice))
                atomic_json(Path('outcome.json'), records)
                self.assertEqual(choice.get('type'), 'move')
                trial.perform_action(choice)
                self.settle(trial)
                remaining = actor.normal_move_actions_used
                records[mode][-1].update(position=actor.position.to_dict(), move_actions_used=remaining)
                if index == 0:
                    self.assertGreaterEqual(actor.position.x, 7)
                    self.assertEqual(remaining, 0)
            self.assertLessEqual(trial.distance_between_units(actor, target), actor.targeting_range())
            attack = dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)
            choice = attack if mode == 'manual' else ai.choose_turn_bundle_action(
                trial, list(trial.current_turn_bundle_units()), 'standard')[0]
            records[mode].append(dict(action=choice))
            atomic_json(Path('outcome.json'), records)
            self.assertEqual((choice.get('type'), choice.get('target_unit_id')), ('attack', target.unit_id))
            trial.perform_action(choice)
            self.settle(trial)
            self.assertFalse(target.alive)
