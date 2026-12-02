"""Replay a signed live AI response input for follow-up samples or profiling."""
import cProfile
import gzip
from hashlib import sha256
import json
from pathlib import Path
import pstats
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SavedResponseTiming(CatChoiceAudit):
    def run_saved_response(self):
        request = self.audit_spec
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        folder = root / request['response_baseline']
        packet = json.loads((folder / 'audit.json').read_text(encoding='utf8'))
        self.assertEqual((packet['request']['hero'], packet['result']['status']), (request['hero'], 'ok'))
        for name in ('opportunity.pkl.gz', 'opportunity.json', 'trigger.json'):
            self.assertEqual(sha256((folder / name).read_bytes()).hexdigest(), packet['artifacts'][name])
        raw = gzip.decompress((folder / 'opportunity.pkl.gz').read_bytes())
        metadata = json.loads((folder / 'opportunity.json').read_text(encoding='utf8'))
        original = json.loads((folder / 'trigger.json').read_text(encoding='utf8'))
        self.assertEqual(sha256(raw).hexdigest(), metadata['input_sha256'])
        self.assertEqual(original['seed'], request['seed'])
        rotation = request['skill'] == 'battle_rotation'
        elapsed = []
        for _ in range(request['response_repetitions']):
            board = self.restore(raw)
            source = next(unit for unit in board.all_units() if unit.hero_code == request['hero'])
            self.assertEqual(len(board.all_units()), original['actual_units'])
            if rotation:
                options = board.pending_damage_choice['options']
                choose = ai.choose_damage_choice_action
                args = (board,)
                candidates = len(options) + 1
            else:
                options = board.reaction_snapshot_for(source)['actions']
                choose = ai.choose_chain_reaction
                args = (board, source, options, 'standard')
                candidates = len(options)
            self.assertEqual(candidates, original['candidates'])
            if request.get('diagnostic'):
                profiler = cProfile.Profile()
            wall, cpu = perf_counter(), process_time()
            choice = profiler.runcall(choose, *args) if request.get('diagnostic') else choose(*args)
            elapsed.append(((perf_counter() - wall) * 1000, (process_time() - cpu) * 1000))
            self.assertEqual(choice, original['choice'])
        numbers = dict(requested_units=original['requested_units'], actual_units=original['actual_units'],
                       seed=original['seed'], candidates=original['candidates'], choice=original['choice'],
                       input_sha256=metadata['input_sha256'], baseline=request['response_baseline'])
        if request.get('diagnostic'):
            profiler.dump_stats('callgraph.pstats')
            functions = sorted(pstats.Stats(profiler).stats.items(), key=lambda entry: entry[1][3], reverse=True)
            atomic_json(Path('profile.json'), numbers | dict(
                samples_wall_cpu_ms=elapsed, functions=[
                    dict(file=Path(filename).name, line=line, name=name, calls=values[1],
                         total_s=values[2], cumulative_s=values[3])
                    for (filename, line, name), values in functions[:30]
                ]))
        else:
            includes_original = not request.get('response_fresh_only', False)
            combined = [*original['samples_wall_cpu_ms'], *elapsed] if includes_original else elapsed
            self.assertEqual(len(combined), 3)
            atomic_json(Path('trigger.json'), numbers | dict(
                samples_wall_cpu_ms=combined, includes_original=includes_original,
                selection=original['selection'], verified_components=[request['skill']]))
