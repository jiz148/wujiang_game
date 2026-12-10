"""Same signed R196 optional choice, actual terminal state, and clean timing."""

import cProfile
from contextlib import nullcontext
import gzip
from hashlib import sha256
import json
from pathlib import Path
import pstats
import random
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_cat_choice import CatChoiceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.mechanics.spartacus import SpartacusAttackPolicy
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class SpartacusResponseTiming(CatChoiceAudit):
    hero = 'excel_r196'
    response_kinds = {'SpartacusSkillSwapTrait': 'optional_swap',
                      'earth_shatter_placement': 'optional_placement'}

    @staticmethod
    def state_bytes(board, owner_id):
        counters = core._id_counter.peek(), base._unit_counter.peek()
        return snapshots.dumps((board, owner_id, {}, random.getstate(), counters))

    @staticmethod
    def rng_witness(board):
        return dict(global_random=sha256(snapshots.dumps(random.getstate())).hexdigest(),
                    battle_random=sha256(snapshots.dumps(board.chess_rng.getstate())).hexdigest(),
                    counters=[core._id_counter.peek(), base._unit_counter.peek()])

    @staticmethod
    def position(board, unit_id):
        unit = board.units.get(unit_id)
        return unit.position.to_dict() if unit is not None and unit.position is not None else None

    @staticmethod
    def compare_state(left, right):
        if left == right:
            return []
        return snapshots.state_differences(snapshots.loads(left), snapshots.loads(right))

    def settle_choice(self, board, choice):
        board.perform_action(choice)
        for _ in range(32):
            if board.pending_chain is None or board.pending_damage_choice is not None:
                break
            board.perform_action({'type': 'chain_skip'})
        self.assertIsNone(board.pending_chain)
        self.assertIsNone(board.pending_damage_choice)
        self.assertFalse(board.pending_followup_actions)
        owner_id = choice['unit_id']
        recipient = choice['target_unit_id']
        unit_id, _, requested_cell = recipient.partition('@')
        terminal = self.state_bytes(board, owner_id)
        proof = dict(terminal_sha256=sha256(terminal).hexdigest(), rng=self.rng_witness(board),
                     owner_position=self.position(board, owner_id),
                     affected_unit=unit_id if recipient != 'decline' else None,
                     actual_position=self.position(board, unit_id),
                     requested_cell=requested_cell or None)
        return terminal, proof

    def replay_signed_optional_response(self):
        spec = self.audit_spec
        kind = self.response_kinds[spec['skill']]
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        relative = spec['response_baseline']
        baseline = root / relative
        encoded = (baseline / 'audit.json').read_bytes()
        source_digest = sha256(encoded).hexdigest()
        ledger = json.loads((root / 'heroes' / f'{self.hero}.json').read_bytes())
        self.assertTrue(any(entry['directory'] == relative and entry['status'] == 'ok'
                            and entry.get('audit_sha256') == source_digest for entry in ledger['attempts']))
        receipt = json.loads(encoded)
        self.assertEqual((spec['hero'], receipt['request']['hero'], receipt['result']['status']),
                         (self.hero, self.hero, 'ok'))

        files = {name: (baseline / name).read_bytes() for name in
                 ('opportunity.pkl.gz', 'opportunity.json', 'trigger.json', 'outcome.json')}
        for name, contents in files.items():
            self.assertEqual(sha256(contents).hexdigest(), receipt['artifacts'][name])
        raw = gzip.decompress(files['opportunity.pkl.gz'])
        metadata, first, original = (json.loads(files[name]) for name in
                                     ('opportunity.json', 'trigger.json', 'outcome.json'))
        self.assertEqual(sha256(raw).hexdigest(), metadata['input_sha256'])
        self.assertEqual((first['seed'], first['requested_units'], first['actual_units']),
                         (spec['seed'], 30, 30))
        self.assertIn(spec['skill'], first['verified_components'])
        self.assertEqual(len(first['samples_wall_cpu_ms']), 1)
        choice = first['choice']
        self.assertEqual(choice, original.get('standard_choice', original.get('choice')))

        direct = self.restore(raw)
        original_prompt = direct.pending_damage_choice
        self.assertIsNotNone(original_prompt)
        self.assertEqual((original_prompt['kind'], original_prompt['unit_id'], choice['type']),
                         (kind, choice['unit_id'], 'damage_choice'))
        self.assertEqual(direct.get_unit(choice['unit_id']).hero_code, self.hero)
        options = list(original_prompt['options'])
        self.assertEqual(options, original['options'])
        self.assertIn(choice['target_unit_id'], [*options, 'decline'])
        initial_count = len(options) + int(kind == 'optional_swap')
        self.assertEqual(first['candidates'], initial_count)
        self.assertEqual(len(direct.all_units()), 30)
        expected, direct_proof = self.settle_choice(direct, choice)
        proof = dict(choice=choice, kind=kind, options=options,
                     input_sha256=metadata['input_sha256'], baseline_receipt_sha256=source_digest,
                     original_action=original_prompt['action_payload'], **direct_proof)

        profiler = cProfile.Profile() if spec.get('diagnostic') else None
        fresh_samples = spec.get('response_fresh_only', False)
        full_position_control = spec.get('response_full_position_control', False)
        repetitions = spec['response_repetitions']
        self.assertEqual(repetitions, 1 if profiler is not None else (3 if fresh_samples else 2))
        elapsed = []
        terminal_digests = []
        for index in range(1, repetitions + 1):
            live = self.restore(raw)
            self.assertEqual(len(live.all_units()), 30)
            prompt = live.pending_damage_choice
            self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['options'], prompt['action_payload']),
                             (kind, choice['unit_id'], options, proof['original_action']))
            before = self.state_bytes(live, choice['unit_id'])
            before_rng = self.rng_witness(live)
            scope = (patch.object(SpartacusAttackPolicy, 'ai_local_optional_position_scoring', False)
                     if full_position_control else nullcontext())
            with scope:
                wall, cpu = perf_counter(), process_time()
                chosen = (profiler.runcall(ai.choose_damage_choice_action, live) if profiler is not None
                          else ai.choose_damage_choice_action(live))
                elapsed.append(((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000))
            probe_diff = self.compare_state(before, self.state_bytes(live, choice['unit_id']))
            atomic_json(Path('outcome.json'), proof | dict(sample=index, observed_choice=chosen,
                                                          choice_mutations=probe_diff))
            self.assertFalse(probe_diff)
            self.assertEqual(self.rng_witness(live), before_rng)
            self.assertEqual(chosen, choice)

            terminal, observed = self.settle_choice(live, chosen)
            terminal_diff = self.compare_state(expected, terminal)
            atomic_json(Path('outcome.json'), proof | dict(sample=index, observed=observed,
                                                          terminal_differences=terminal_diff))
            self.assertFalse(terminal_diff)
            # Pickle can encode equal states with different memo sharing after an AI probe.
            terminal_digests.append(observed.pop('terminal_sha256'))
            self.assertEqual(observed, {key: value for key, value in direct_proof.items()
                                        if key != 'terminal_sha256'})

        atomic_json(Path('outcome.json'), proof | dict(replayed_terminal_sha256=terminal_digests,
                                                       terminal_differences=[]))
        common = dict(requested_units=30, actual_units=30, seed=first['seed'], candidates=first['candidates'],
                      choice=choice, options=options, optional_decline=True, total_branches=len(options) + 1,
                      input_sha256=metadata['input_sha256'], response_baseline=relative,
                      baseline_runtime_sha256=receipt.get('runtime_sha256'), full_position_control=full_position_control)
        if profiler is not None:
            profiler.dump_stats('callgraph.pstats')
            functions = sorted(pstats.Stats(profiler).stats.items(), key=lambda row: row[1][3], reverse=True)
            atomic_json(Path('profile.json'), common | dict(
                samples_wall_cpu_ms=elapsed, functions=[
                    dict(file=Path(filename).name, line=line, name=name,
                         calls=values[1], total_s=values[2], cumulative_s=values[3])
                    for (filename, line, name), values in functions[:40]],
            ))
        else:
            atomic_json(Path('trigger.json'), common | dict(
                samples_wall_cpu_ms=elapsed if fresh_samples else [*first['samples_wall_cpu_ms'], *elapsed],
                includes_original=not fresh_samples,
                repeated_wall_cpu_ms=elapsed, verified_components=[spec['skill']],
                selection=first['selection'],
            ))
