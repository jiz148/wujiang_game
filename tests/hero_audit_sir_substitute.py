"""R159's lethal substitution and real optional-choice timing on 30-unit boards."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SirSubstituteAudit(GreatGodAudit):
    def threat_board(self, *, legal_allies=True, experiment_first=False):
        sir, attacker, outside = (create_hero(code, side) for code, side in
                                  (('excel_r159', 1), ('bard', 2), ('elite_soldier', 1)))
        pieces = [(sir, 4, 4), (attacker, 5, 4), (outside, 10, 4)]
        turn = [attacker, sir, outside]
        cheap = valuable = None
        if legal_allies:
            cheap, valuable = create_hero('elite_soldier', 1), create_hero('ellie', 1)
            pieces.extend([(cheap, 9, 9), (valuable, 4, 3 if experiment_first else 9)])
            if experiment_first:
                turn.insert(0, valuable)
            else:
                turn.append(valuable)
            turn.append(cheap)
        board = self.make_board(pieces, turn)
        attacker.base_stats.attack = 10
        sir.current_hp = 1
        attack = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=sir.unit_id)
        return board, sir, attacker, outside, cheap, valuable, attack

    def open_lethal_window(self, board, attack):
        board.perform_action(attack)
        for _ in range(16):
            if board.pending_chain is None or board.pending_damage_choice is not None:
                break
            board.perform_action({'type': 'chain_skip'})
        prompt = board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual((prompt['kind'], prompt['unit_id']), ('optional_unit_selection', attack['target_unit_id']))
        self.assertEqual(prompt['choice_context']['r159_substitute'], attack['target_unit_id'])
        return prompt

    @staticmethod
    def select(actor, target):
        return dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=target)

    @staticmethod
    def restore_board():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def substitute_free_choice(self):
        board, sir, attacker, outside, cheap, valuable, attack = self.threat_board()
        sir.add_status(StatModifierStatus('审计永久魔上限', mana_delta=3), source=sir)
        sir.current_mana = 0.5
        sir.add_status(core.StatusEffect('审计临时状态', duration=2), source=attacker)
        cheap.shields = 1
        cheap.magic_immunity = True
        self.assertLess(cheap.level, valuable.level)
        self.assertEqual(board.damage_rule.calculate_damage(attacker.stat('attack'), sir.stat('defense')), 1)
        prompt = self.open_lethal_window(board, attack)
        self.assertEqual(set(prompt['options']), {cheap.unit_id, valuable.unit_id})
        self.assertIsNone(board.pending_chain)
        self.assertEqual((sir.current_hp, sir.current_mana, cheap.current_hp), (1, 0.5, cheap.max_health))
        self.save_board(board, sir, '实际致命普攻已到替身选择，11×11边界有低阶戴盾友军及高阶友军')

        rejected = self.restore_board()
        for invalid in (outside.unit_id, attacker.unit_id, sir.unit_id):
            with self.assertRaises(core.ActionError):
                rejected.perform_action(self.select(sir, invalid))
            self.assertEqual(rejected.pending_damage_choice['prompt_id'], prompt['prompt_id'])
        rejected.perform_action(self.select(sir, 'decline'))
        self.settle(rejected)
        self.assertNotIn(sir.unit_id, rejected.units)
        self.assertTrue(all(unit.unit_id in rejected.units for unit in (cheap, valuable, outside)))

        def play(trial, choice):
            trial.perform_action(choice)
            self.settle(trial)
            source = trial.get_unit(sir.unit_id)
            self.assertIsNone(trial.pending_damage_choice)
            self.assertTrue(source.alive)
            self.assertEqual((source.current_hp, source.current_mana, source.max_mana()), (source.max_health, 3, 3))
            self.assertFalse(source.has_status('审计临时状态'))
            self.assertTrue(source.has_status('审计永久魔上限'))
            self.assertEqual((source.player_id, source.position), (1, core.Position(4, 4)))
            self.assertNotIn(cheap.unit_id, trial.units)
            self.assertTrue(any(unit.unit_id == cheap.unit_id for unit in trial.destroyed_units))
            self.assertTrue(all(unit.unit_id in trial.units for unit in (valuable, outside, attacker)))
            return dict(sacrificed=cheap.unit_id, restored_hp=source.current_hp, restored_mana=source.current_mana)

        manual = self.select(sir, cheap.unit_id)
        record = dict(incoming=attack, declined_survives=False, candidate_ids=prompt['options'], manual=manual,
                      manual_result=play(board, manual))
        standard = self.restore_board()
        actual_units = len(standard.all_units())
        wall_start, cpu_start = perf_counter(), process_time()
        choice = ai.choose_damage_choice_action(standard)
        elapsed = [(perf_counter() - wall_start) * 1000, (process_time() - cpu_start) * 1000]
        record['standard_choice'] = choice
        atomic_json(Path('outcome.json'), record)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    selection='标准AI从正式致命替身提示读取备选友军并评分选出代替者',
                    verified_components=['r159_substitute'], seed=self.audit_spec['seed'],
                    candidates=len(prompt['options']), candidate_ids=prompt['options'],
                    choice=choice, samples_wall_cpu_ms=[elapsed]))
        self.assertEqual(choice, manual)
        record['standard_result'] = play(standard, choice)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(record['manual_result'], record['standard_result'])

    def substitute_needs_real_lethal_damage_and_ally(self):
        record = []
        for scenario in ('nonlethal', 'shielded', 'no_legal_ally'):
            board, sir, attacker, outside, cheap, valuable, attack = self.threat_board(
                legal_allies=scenario != 'no_legal_ally')
            self.assertEqual(len(board.all_units()), 30)
            if scenario == 'nonlethal':
                sir.current_hp = 1.25
            if scenario == 'shielded':
                sir.shields = 1
            board.perform_action(attack)
            self.assertIsNone(board.pending_damage_choice)
            self.assertIsNone(board.pending_chain)
            self.assertEqual((sir.alive, sir.current_hp, sir.total_shields()),
                             {'nonlethal': (True, 0.25, 0), 'shielded': (True, 1, 0),
                              'no_legal_ally': (False, 0, 0)}[scenario])
            self.assertTrue(all(unit.unit_id in board.units for unit in (attacker, outside, cheap, valuable)
                                if unit is not None))
            record.append(dict(scenario=scenario, incoming=attack, alive=sir.alive, hp=sir.current_hp,
                               shields=sir.total_shields(), displayed_substitute=False))
        atomic_json(Path('outcome.json'), record)

    def substitute_resets_capacity(self):
        board, sir, attacker, _, cheap, researcher, attack = self.threat_board(experiment_first=True)
        original_capacity = sir.max_mana()
        board.perform_action(dict(type='skill', unit_id=researcher.unit_id, skill_code='experiment',
                                  target_unit_id=sir.unit_id))
        self.settle(board)
        self.assertTrue(sir.has_status('实验'))
        self.assertEqual((sir.current_mana, sir.max_mana()), (original_capacity + 2, original_capacity + 2))
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertIs(board.current_turn_unit(), attacker)
        self.open_lethal_window(board, attack)
        self.save_board(board, sir, '艾莉正式实验使魔上限+2，替身清除实验时须按最终魔上限恢复')
        selection = self.select(sir, cheap.unit_id)
        board.perform_action(selection)
        self.settle(board)
        source = board.get_unit(sir.unit_id)
        record = dict(incoming=attack, selection=selection, original_capacity=original_capacity,
                      experiment_capacity=original_capacity + 2, resulting_capacity=source.max_mana(),
                      resulting_mana=source.current_mana, resulting_hp=source.current_hp,
                      experiment_active=source.has_status('实验'), countdown_active=source.has_status('实验倒计时'),
                      victim_survives=cheap.unit_id in board.units)
        atomic_json(Path('outcome.json'), record)
        self.assertFalse(record['victim_survives'])
        self.assertFalse(record['experiment_active'])
        self.assertFalse(record['countdown_active'])
        self.assertEqual(source.current_hp, source.max_health)
        self.assertEqual((source.current_mana, source.max_mana()), (original_capacity, original_capacity))
