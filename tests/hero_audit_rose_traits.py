"""Formal R155 storm traits and shared protection reactions."""

import gzip
from pathlib import Path
import time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class RoseTraitAudit(GreatGodAudit):
    def cast_storm(self, board, caster, left, top):
        board.perform_action(dict(type='skill', unit_id=caster.unit_id, skill_code='chainsaw_storm',
                                  cells=[dict(x=x, y=y) for x in range(left, left + 5) for y in range(top, top + 5)]))
        self.settle(board)

    def pass_turn(self, board, next_actor):
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertIs(board.current_turn_unit(), next_actor)

    @staticmethod
    def basic(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id, **target.position.to_dict())

    def storm_guard_ends_after_movement(self):
        rose, attacker = create_hero('excel_r155', 1), create_hero('excel_r102', 2)
        board = self.make_board([(rose, 6, 4), (attacker, 7, 3)], (rose, attacker))
        rose.max_health = rose.current_hp = 8
        attacker.base_stats.attack = 8
        self.cast_storm(board, rose, 2, 2)
        self.assertEqual(rose.attack_actions_per_turn(), 2)
        self.assertFalse(rose.magic_immunity)
        self.pass_turn(board, attacker)
        pierce = dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce',
                      cells=[dict(x=6, y=4), dict(x=7, y=4)])
        wall, cpu = time.perf_counter(), time.process_time()
        board.perform_action(pierce)
        self.settle(board)
        elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual(rose.current_hp, 8)
        board.perform_action(self.basic(attacker, rose))
        self.settle(board)
        self.assertLess(rose.current_hp, 8)
        before_exit = rose.current_hp
        self.pass_turn(board, rose)
        board.perform_action(dict(type='move', unit_id=rose.unit_id, x=7, y=4))
        self.settle(board)
        self.assertEqual((rose.position, rose.attack_actions_per_turn()), (core.Position(7, 4), 1))
        self.pass_turn(board, attacker)
        board.perform_action(pierce)
        self.settle(board)
        self.assertLess(rose.current_hp, before_exit)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
            samples_wall_cpu_ms=[elapsed], verified_components=['ChainsawRoseTrait'],
            selection='电锯风暴内使用正式穿刺测技能免伤', action=pierce,
            in_storm_skill_hp=8, in_storm_basic_hp=before_exit, outside_skill_hp=rose.current_hp))

    def namesake_storm_actual_turns(self):
        rose, rival, control = (create_hero(code, side) for code, side in
                                (('excel_r155', 1), ('excel_r155', 2), ('bard', 1)))
        board = self.make_board([(rose, 6, 5), (rival, 7, 5), (control, 6, 6)], (rival, rose, control))
        for unit in (rose, rival, control):
            unit.max_health = unit.current_hp = 8
        control.base_stats.speed = 5
        self.cast_storm(board, rival, 4, 3)
        self.pass_turn(board, rose)
        self.assertEqual((rose.stat('speed'), control.stat('speed'), rose.attack_actions_per_turn()), (4, 3, 2))
        self.assertEqual(rival.current_hp, 8)
        wall, cpu = time.perf_counter(), time.process_time()
        self.pass_turn(board, control)
        elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual((rose.current_hp, control.current_hp, control.stat('speed')), (8, 8, 3))
        self.pass_turn(board, rival)
        self.assertLess(control.current_hp, 8)
        self.assertEqual((rose.current_hp, rival.current_hp, rival.stat('speed')), (8, 8, 4))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
            samples_wall_cpu_ms=[elapsed], verified_components=['StormSelfImmunityTrait'],
            selection='另一名玫瑰正式施放的电锯风暴，推进同名免疫者本人轮末', action={'type': 'end_turn'},
            target_hp=rose.current_hp, target_speed=rose.stat('speed'), covered_control_hp=control.current_hp))

    def melee_storm_board(self):
        rose, enemy = create_hero('excel_r155', 1), create_hero('bard', 2)
        board = self.make_board([(rose, 5, 5), (enemy, 6, 5)], (rose, enemy))
        rose.max_health, rose.current_hp = 20, 2
        enemy.max_health = enemy.current_hp = 20
        enemy.base_stats.defense = 1
        rose.current_mana = enemy.current_mana = 0
        self.cast_storm(board, rose, 2, 3)
        self.assertEqual(rose.attack_actions_per_turn(), 2)
        return board, rose, enemy

    def double_attack_heals_and_shield_does_not(self):
        board, rose, enemy = self.melee_storm_board()
        enemy.shields = 1
        attack = self.basic(rose, enemy)
        board.perform_action(attack)
        self.settle(board)
        self.assertEqual((enemy.current_hp, enemy.total_shields(), rose.current_hp, rose.attacks_used), (20, 0, 2, 1))
        board.perform_action(attack)
        self.settle(board)
        self.assertEqual((enemy.current_hp, rose.current_hp, rose.attacks_used), (19, 12, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(attack)
        self.pass_turn(board, enemy)
        self.pass_turn(board, rose)
        self.assertEqual(rose.current_hp, 12)
        board.perform_action(dict(type='move', unit_id=rose.unit_id,
                                  path=[dict(x=6, y=6), dict(x=7, y=6)]))
        self.settle(board)
        self.assertEqual((rose.position, rose.attack_actions_per_turn()), (core.Position(7, 6), 1))
        hp = enemy.current_hp
        board.perform_action(self.basic(rose, enemy))
        self.settle(board)
        self.assertLess(enemy.current_hp, hp)
        self.assertEqual((rose.current_hp, rose.attacks_used), (12, 1))
        with self.assertRaises(core.ActionError):
            board.perform_action(self.basic(rose, enemy))

    def standard_storm_attacks_twice(self):
        board, rose, enemy = self.melee_storm_board()
        for code in ('machine_gun', 'storm_shift'):
            skill = rose.get_skill(code)
            skill.sync_turn_scope(board)
            skill.uses_this_turn = 1
        self.save_board(board, rose, '玫瑰站在风暴内、邻近受伤可吸血目标，同轮机枪和移动风暴已用')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        records = {}
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            actor, target = trial.get_unit(rose.unit_id), trial.get_unit(enemy.unit_id)
            records[mode] = []
            for usage, expected in enumerate((12, 20), start=1):
                action = self.basic(actor, target) if mode == 'manual' else ai.choose_turn_bundle_action(
                    trial, list(trial.current_turn_bundle_units()), 'standard')[0]
                records[mode].append(dict(action=action))
                atomic_json(Path('outcome.json'), records)
                self.assertEqual((action.get('type'), action.get('target_unit_id')), ('attack', target.unit_id))
                trial.perform_action(action)
                self.settle(trial)
                self.assertEqual((actor.attacks_used, actor.current_hp, target.current_hp), (usage, expected, 20 - usage))
                records[mode][-1].update(rose_hp=actor.current_hp, enemy_hp=target.current_hp)
            atomic_json(Path('outcome.json'), records)

    def protection_free_choice(self):
        rose, ally, first, second = (create_hero(code, side) for code, side in
                                    (('excel_r155', 1), ('elite_soldier', 1), ('excel_r102', 2), ('bard', 2)))
        board = self.make_board([(rose, 5, 5), (ally, 6, 5), (first, 4, 5), (second, 5, 4)],
                                (first, second, rose, ally))
        rose.current_hp, rose.current_mana = 0.25, 2
        ally.max_health = ally.current_hp = 8
        first.base_stats.attack = second.base_stats.attack = 10
        incoming = dict(type='skill', unit_id=first.unit_id, skill_code='pierce', cells=[dict(x=5, y=5), dict(x=6, y=5)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), rose.unit_id)
        self.assertEqual(rose.get_skill('protection').chain_speed, 2)
        self.save_board(board, rose, '无风暴免伤，玫瑰和友军同时被正式穿刺，保护可救玫瑰')
        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        skipped = CatChoiceAudit.restore(raw)
        self.settle(skipped)
        self.assertNotIn(rose.unit_id, skipped.units)
        records = dict(skipped_survives=False)
        control = dict(type='chain_react', unit_id=rose.unit_id, action_code='protection', target_unit_id=rose.unit_id)
        for mode in ('manual', 'standard'):
            trial = CatChoiceAudit.restore(raw)
            source, friend = trial.get_unit(rose.unit_id), trial.get_unit(ally.unit_id)
            shield = source.get_skill('protection')
            queued = trial.pending_chain.queued_action
            action = control if mode == 'manual' else ai.choose_chain_reaction(
                trial, source, trial.reaction_snapshot_for(source)['actions'], 'standard')
            records[mode] = dict(action=action)
            atomic_json(Path('outcome.json'), records)
            self.assertEqual((action or {}).get('action_code'), 'protection')
            trial.perform_action(action)
            self.settle(trial)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields, shield.uses_this_turn),
                             (0.25, 1, 1, 1))
            self.assertLess(friend.current_hp, 8)
            self.assertEqual(friend.protection_shields, 0)
            self.assertFalse(shield.can_react_to(trial, source, queued)[0])
            next_attacker = trial.get_unit(second.unit_id)
            self.pass_turn(trial, next_attacker)
            self.assertEqual(source.protection_shields, 0)
            trial.perform_action(self.basic(next_attacker, source))
            self.assertEqual(trial.pending_chain.current_unit_id(), source.unit_id)
            trial.perform_action(control)
            self.settle(trial)
            self.assertEqual((source.current_hp, source.current_mana, source.protection_shields, shield.uses_this_turn),
                             (0.25, 0, 1, 1))
            records[mode].update(hp=source.current_hp, mana=source.current_mana, ally_hp=friend.current_hp)
        atomic_json(Path('outcome.json'), records)
