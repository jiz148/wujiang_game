"""Replay the signed R194 attack-swap window through the complete Standard AI."""

import cProfile
import gzip
from hashlib import sha256
import json
from pathlib import Path
import pstats
import random
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class AlexanderSwapTiming(CatChoiceAudit):
    @staticmethod
    def rng_witness(board):
        return dict(
            global_random=sha256(snapshots.dumps(random.getstate())).hexdigest(),
            battle_random=sha256(snapshots.dumps(board.chess_rng.getstate())).hexdigest(),
            counters=[core._id_counter.peek(), base._unit_counter.peek()],
        )

    def finish_swap(self, board, action):
        board.perform_action(action)
        self.settle(board)
        self.assertIsNone(board.pending_damage_choice)
        self.assertIsNone(board.pending_chain)
        self.assertFalse(board.pending_followup_actions)

        rng = self.rng_witness(board)
        actor, partner = (board.get_unit(action[key]) for key in ('unit_id', 'target_unit_id'))
        return dict(
            finished=sha256(snapshots.dumps((board, actor.unit_id, {}, random.getstate(),
                                              tuple(rng['counters'])))).hexdigest(),
            rng=rng,
            actor=actor.position.to_dict(),
            partner=partner.position.to_dict(),
        )

    def replay_signed_attack_swap(self):
        spec = self.audit_spec
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        baseline = root / spec['response_baseline']
        receipt = json.loads((baseline / 'audit.json').read_text(encoding='utf8'))
        self.assertEqual((receipt['request']['hero'], receipt['result']['status']), ('excel_r194', 'ok'))
        for filename in ('opportunity.pkl.gz', 'opportunity.json', 'trigger.json'):
            self.assertEqual(sha256((baseline / filename).read_bytes()).hexdigest(), receipt['artifacts'][filename])
        raw = gzip.decompress((baseline / 'opportunity.pkl.gz').read_bytes())
        metadata = json.loads((baseline / 'opportunity.json').read_text(encoding='utf8'))
        original = json.loads((baseline / 'trigger.json').read_text(encoding='utf8'))
        self.assertEqual(sha256(raw).hexdigest(), metadata['input_sha256'])
        self.assertEqual((spec['hero'], original['seed']), ('excel_r194', spec['seed']))
        self.assertEqual((original['requested_units'], original['actual_units']), (30, 30))

        proof_board = self.restore(raw)
        prompt = proof_board.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt['kind'], 'attack_swap')
        choice = original['choice']
        self.assertEqual((choice['type'], choice['unit_id']), ('damage_choice', prompt['unit_id']))
        self.assertEqual(proof_board.get_unit(choice['unit_id']).hero_code, 'excel_r194')
        options = list(prompt['options'])
        self.assertEqual(len(options), original['candidates'])
        if 'options' in original:
            self.assertEqual(options, original['options'])
        self.assertIn(choice['target_unit_id'], options)
        context = dict(
            input_sha256=metadata['input_sha256'], choice=choice, options=options,
            formal_attack=prompt['action_payload'], event_index=prompt['event_index'],
        )
        expected = self.finish_swap(proof_board, choice)
        proof = context | expected
        profiler = cProfile.Profile() if spec.get('diagnostic') else None
        fresh_only = spec.get('response_fresh_only', False)
        self.assertEqual(spec['response_repetitions'], 1 if profiler else (3 if fresh_only else 2))

        elapsed = []
        for sample in range(spec['response_repetitions']):
            board = self.restore(raw)
            self.assertEqual(len(board.all_units()), 30)
            live_prompt = board.pending_damage_choice
            self.assertEqual((live_prompt['kind'], live_prompt['options'], live_prompt['action_payload']),
                             ('attack_swap', options, context['formal_attack']))
            before_rng = self.rng_witness(board)
            wall, cpu = perf_counter(), process_time()
            if profiler is not None:
                chosen = profiler.runcall(ai.choose_damage_choice_action, board)
            else:
                chosen = ai.choose_damage_choice_action(board)
            elapsed.append(((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000))
            after_rng = self.rng_witness(board)
            atomic_json(Path('outcome.json'), proof | dict(
                divergent_sample=sample + 1, actual_choice=chosen, before_rng=before_rng, after_rng=after_rng))
            self.assertEqual(chosen, choice)
            self.assertEqual(board.pending_damage_choice['options'], options)
            self.assertEqual(after_rng, before_rng)
            observed = self.finish_swap(board, chosen)
            atomic_json(Path('outcome.json'), proof | dict(divergent_sample=sample + 1, observed=observed))
            self.assertEqual(observed, expected)

        if previous := spec.get('previous_execution'):
            past = root / previous
            past_receipt = json.loads((past / 'audit.json').read_text(encoding='utf8'))
            self.assertEqual((past_receipt['request']['hero'], past_receipt['result']['status']), ('excel_r194', 'ok'))
            previous_outcome = (past / 'outcome.json').read_bytes()
            self.assertEqual(sha256(previous_outcome).hexdigest(), past_receipt['artifacts']['outcome.json'])
            self.assertEqual(proof, json.loads(previous_outcome))
        atomic_json(Path('outcome.json'), proof)
        common = dict(requested_units=30, actual_units=30, seed=original['seed'],
                      candidates=len(options), choice=choice, options=options,
                      input_sha256=metadata['input_sha256'], response_baseline=spec['response_baseline'],
                      baseline_runtime_sha256=receipt.get('runtime_sha256'))
        if profiler is not None:
            profiler.dump_stats('callgraph.pstats')
            functions = sorted(pstats.Stats(profiler).stats.items(), key=lambda row: row[1][3], reverse=True)
            atomic_json(Path('profile.json'), common | dict(
                samples_wall_cpu_ms=elapsed,
                functions=[dict(file=Path(filename).name, line=line, name=name, calls=values[1],
                                total_s=values[2], cumulative_s=values[3])
                           for (filename, line, name), values in functions[:40]],
            ))
        else:
            self.assertEqual(len(original['samples_wall_cpu_ms']), 1)
            atomic_json(Path('trigger.json'), common | dict(
                samples_wall_cpu_ms=elapsed if fresh_only else [*original['samples_wall_cpu_ms'], *elapsed],
                includes_original=not fresh_only,
                repeated_wall_cpu_ms=elapsed,
                verified_components=[spec['skill']], selection='签名普攻换位窗口，完整标准选招与实际结算一致',
            ))
