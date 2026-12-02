"""Repeat only the full Standard decision on R194's signed Sword-bond board."""

import cProfile
import gzip
from hashlib import sha256
import json
from pathlib import Path
import pstats
import random

from hero_audit_alexander_swap_timing import AlexanderSwapTiming
from hero_audit_jera_travel import JeraTravelAudit
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class AlexanderBondTurnTiming(AlexanderSwapTiming):
    baseline = 'cases/02225a9941cd469a866ae6d082f56978'
    bond = 'chess_synergy_pierce'

    def finish_bond(self, board, action, defeated):
        actor = board.get_unit(action['unit_id'])
        before = actor.position
        declared = board.build_queued_action(action)
        self.assertCountEqual(declared.target_unit_ids, defeated)
        board.perform_action(action)
        self.settle(board)
        self.assertIsNone(board.pending_chain)
        self.assertIsNone(board.pending_damage_choice)
        self.assertFalse(board.pending_followup_actions)
        self.assertTrue(all(unit_id not in board.units for unit_id in defeated))
        self.assertEqual((actor.position, actor.current_mana, actor.get_skill(self.bond).uses_this_turn,
                          actor.get_skill('pierce').uses_this_turn), (before, 0, 1, 0))
        rng = self.rng_witness(board)
        terminal = (board, actor.unit_id, {}, random.getstate(), tuple(rng['counters']))
        return dict(board_sha256=sha256(snapshots.dumps(terminal)).hexdigest(), rng=rng,
                    actor_position=actor.position.to_dict(), defeated=defeated)

    def replay_signed_sword_bond_turn(self):
        spec = self.audit_spec
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        relative = spec.get('bond_baseline', self.baseline)
        signed = (root / relative).resolve()
        self.assertEqual(signed.parent, (root / 'cases').resolve())
        raw_receipt = (signed / 'audit.json').read_bytes()
        receipt = json.loads(raw_receipt)
        ledger = json.loads((root / 'heroes/excel_r194.json').read_text(encoding='utf8'))
        entry = next(item for item in ledger['attempts'] if item['directory'] == relative)
        self.assertEqual(sha256(raw_receipt).hexdigest(), entry['audit_sha256'])
        request = receipt['request']
        self.assertEqual((request['hero'], request['case_id'], request['skill'], receipt['result']['status']),
                         ('excel_r194', 'alexander-sword-bond', self.bond, 'ok'))
        self.assertEqual(receipt['worker_limits'], {'cpu_percent': 5, 'memory_mb': 768})
        self.assertEqual((request['units'], request['seed']), (30, spec['seed']))

        artifacts = {}
        for name in ('opportunity.pkl.gz', 'opportunity.json', 'trigger.json', 'outcome.json'):
            data = artifacts[name] = (signed / name).read_bytes()
            self.assertEqual(sha256(data).hexdigest(), receipt['artifacts'][name])
        raw = gzip.decompress(artifacts['opportunity.pkl.gz'])
        metadata = json.loads(artifacts['opportunity.json'])
        original = json.loads(artifacts['trigger.json'])
        original_outcome = json.loads(artifacts['outcome.json'])
        self.assertEqual(sha256(raw).hexdigest(), metadata['input_sha256'])
        self.assertEqual((metadata['actor_code'], original['requested_units'], original['actual_units'], original['seed']),
                         ('excel_r194', 30, 30, spec['seed']))
        self.assertEqual(len(original['samples_wall_cpu_ms']), 1)
        choice = original['choice']
        self.assertEqual(choice, original_outcome['standard_choice'])
        self.assertEqual((choice['type'], choice['skill_code']), ('skill', self.bond))
        defeated = original_outcome['standard_result']['defeated']
        self.assertEqual(len(defeated), 2)

        expected = self.finish_bond(self.restore(raw), choice, defeated)
        context = dict(input_sha256=metadata['input_sha256'], baseline_case=relative,
                       baseline_runtime_sha256=receipt['runtime_sha256'], requested_units=30, actual_units=30,
                       seed=original['seed'], candidates=original['candidates'], choice=choice, timed='full')
        result = context | dict(terminal=expected)
        profiler = cProfile.Profile() if spec.get('diagnostic') else None
        fresh_only = spec.get('response_fresh_only', False)
        elapsed = []
        for sample in range(1 if profiler else (3 if fresh_only else 2)):
            board = self.restore(raw)
            actor = board.get_unit(choice['unit_id'])
            self.assertEqual((len(board.all_units()), actor.hero_code), (30, 'excel_r194'))
            self.assertIn(actor, board.current_turn_bundle_units())
            before_rng = self.rng_witness(board)
            if profiler is None:
                action, timing, candidates = JeraTravelAudit.standard_choice(board, actor)
            else:
                action, timing, candidates = profiler.runcall(JeraTravelAudit.standard_choice, board, actor)
            elapsed.append(timing)
            after_rng = self.rng_witness(board)
            progress = dict(sample=sample + 1, actual_choice=action, actual_candidates=candidates,
                            before_rng=before_rng, after_rng=after_rng, wall_cpu_ms=elapsed)
            atomic_json(Path('outcome.json'), result | progress)
            self.assertEqual((action, candidates), (choice, original['candidates']))
            self.assertEqual(after_rng, before_rng)
            observed = self.finish_bond(board, action, defeated)
            atomic_json(Path('outcome.json'), result | progress | dict(actual_terminal=observed))
            self.assertEqual(observed, expected)

        if previous := spec.get('previous_execution'):
            folder = root / previous
            receipt = json.loads((folder / 'audit.json').read_text(encoding='utf8'))
            historical = (folder / 'outcome.json').read_bytes()
            self.assertEqual(sha256(historical).hexdigest(), receipt['artifacts']['outcome.json'])
            self.assertEqual(json.loads(historical)['terminal'], expected)
        atomic_json(Path('outcome.json'), result)
        if profiler is None:
            atomic_json(Path('trigger.json'), context | dict(
                samples_wall_cpu_ms=elapsed if fresh_only else [*original['samples_wall_cpu_ms'], *elapsed],
                repeated_wall_cpu_ms=elapsed, includes_original=not fresh_only,
                verified_components=[self.bond], selection='签名三剑羁绊局的完整标准选招，同动作、终盘及随机状态'))
        else:
            profiler.dump_stats('callgraph.pstats')
            ordered = sorted(pstats.Stats(profiler).stats.items(), key=lambda item: item[1][3], reverse=True)
            atomic_json(Path('profile.json'), context | dict(samples_wall_cpu_ms=elapsed, functions=[
                dict(file=Path(file).name, line=line, name=name, calls=values[1],
                     total_s=values[2], cumulative_s=values[3])
                for (file, line, name), values in ordered[:40]
            ]))
