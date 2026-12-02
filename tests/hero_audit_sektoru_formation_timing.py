"""Matched signed R193 formation timings and actual terminal state comparison."""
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


class SektoruFormationTiming(CatChoiceAudit):
    def replay_both_choices(self):
        request = self.audit_spec
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        source = root / request['response_baseline']
        packet = json.loads((source / 'audit.json').read_text(encoding='utf8'))
        self.assertEqual((packet['request']['hero'], packet['result']['status']), (request['hero'], 'ok'))
        for name in ('opportunity.pkl.gz', 'opportunity.json', 'trigger.json'):
            self.assertEqual(sha256((source / name).read_bytes()).hexdigest(), packet['artifacts'][name])
        raw = gzip.decompress((source / 'opportunity.pkl.gz').read_bytes())
        info = json.loads((source / 'opportunity.json').read_text(encoding='utf8'))
        observed = json.loads((source / 'trigger.json').read_text(encoding='utf8'))
        self.assertEqual(sha256(raw).hexdigest(), info['input_sha256'])
        self.assertEqual(observed['seed'], request['seed'])
        wanted_choices = [observed['choice'], observed['second_choice']]
        wanted_counts = [observed['candidates'], observed['second_candidates']]
        stages = [[], []]
        finished, options = [], []
        profile = cProfile.Profile() if request.get('diagnostic') else None
        for _ in range(request['response_repetitions']):
            board = self.restore(raw)
            self.assertEqual(len(board.all_units()), observed['actual_units'])
            offered = []
            for index, (wanted, count) in enumerate(zip(wanted_choices, wanted_counts)):
                prompt = board.pending_damage_choice
                self.assertEqual(prompt['kind'], 'formation')
                ids = list(prompt['options'])
                offered.append(ids)
                self.assertEqual(len(ids), count)
                before = (perf_counter(), process_time())
                if profile is not None and index == 0:
                    chosen = profile.runcall(ai.choose_damage_choice_action, board)
                else:
                    chosen = ai.choose_damage_choice_action(board)
                stages[index].append(((perf_counter() - before[0]) * 1000, (process_time() - before[1]) * 1000))
                self.assertEqual(chosen, wanted)
                board.perform_action(chosen)
            self.assertIsNone(board.pending_damage_choice)
            options.append(offered)
            ids = core._id_counter.peek(), base._unit_counter.peek()
            finished.append(sha256(snapshots.dumps((board, wanted_choices[0]['unit_id'], {},
                              random.getstate(), ids))).hexdigest())
        proof = dict(input_sha256=info['input_sha256'], options=options[0],
                     choices=wanted_choices, finished=finished[0])
        self.assertTrue(all(result == finished[0] for result in finished))
        self.assertTrue(all(result == options[0] for result in options))
        if legacy := request.get('previous_execution'):
            past = root / legacy
            receipt = json.loads((past / 'audit.json').read_text(encoding='utf8'))
            predecessor = (past / 'outcome.json').read_bytes()
            self.assertEqual(sha256(predecessor).hexdigest(), receipt['artifacts']['outcome.json'])
            self.assertEqual(proof, json.loads(predecessor))
        atomic_json(Path('outcome.json'), proof)
        common = dict(requested_units=30, actual_units=observed['actual_units'],
                      seed=observed['seed'], candidates=wanted_counts[0], second_candidates=wanted_counts[1],
                      choice=wanted_choices[0], second_choice=wanted_choices[1], input_sha256=info['input_sha256'])
        if profile is not None:
            profile.dump_stats('callgraph.pstats')
            functions = sorted(pstats.Stats(profile).stats.items(), key=lambda item: item[1][3], reverse=True)
            atomic_json(Path('profile.json'), common | dict(
                samples_wall_cpu_ms=stages[0], functions=[
                    dict(file=Path(filename).name, line=line, name=name, calls=values[1],
                         total_s=values[2], cumulative_s=values[3])
                    for (filename, line, name), values in functions[:40]
                ]))
        else:
            atomic_json(Path('trigger.json'), common | dict(
                samples_wall_cpu_ms=stages[0], second_wall_cpu_ms=stages[1],
                verified_components=['SektoruMovedByAllyTrait'],
                selection='真实双步布阵逐步标准选招，两处同盘重放均保持相同实际动作和结算'))
