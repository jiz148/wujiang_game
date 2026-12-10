"""Finish the three Standard-choice samples on the signed summoned-sword board."""

import gzip
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_dao_answered import DaoAnsweredAudit
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_types import difficulty_profile
from wujiang.tools.ai_stress import atomic_json


class DaoSwordTiming(DaoAnsweredAudit):
    def repeat_signed_sword_turn(self):
        spec = self.audit_spec
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        folder = root / spec['response_baseline']
        receipt = json.loads((folder / 'audit.json').read_bytes())
        self.assertEqual((receipt['request']['hero'], receipt['result']['status']), ('excel_r162', 'ok'))
        self.assertEqual(receipt['worker_limits'], {'cpu_percent': 5, 'memory_mb': 768})
        for filename in ('opportunity.pkl.gz', 'opportunity.json', 'trigger.json', 'outcome.json'):
            self.assertEqual(sha256((folder / filename).read_bytes()).hexdigest(), receipt['artifacts'][filename])
        raw = gzip.decompress((folder / 'opportunity.pkl.gz').read_bytes())
        metadata = json.loads((folder / 'opportunity.json').read_bytes())
        trigger = json.loads((folder / 'trigger.json').read_bytes())
        original = json.loads((folder / 'outcome.json').read_bytes())
        self.assertEqual(sha256(raw).hexdigest(), metadata['input_sha256'])
        self.assertEqual((trigger['requested_units'], trigger['actual_units'], trigger['seed']), (30, 30, spec['seed']))
        samples = trigger['samples_wall_cpu_ms']
        self.assertEqual(len(samples), 1)
        self.assertGreater(samples[0][0], 200.0)
        expected = trigger['selection']
        expected_defeated = original['standard_result']['defeated']

        for _ in range(2):
            battle = CatChoiceAudit.restore(raw)
            sword = battle.get_unit(expected['unit_id'])
            owner = battle.get_unit(sword.summoner_id)
            self.assertEqual(sword.hero_code, 'dao_sword')
            self.assertEqual(len(battle.all_units()), 30)
            action = next(row for row in battle.action_snapshot_for(sword)['actions'] if row['code'] == 'attack')
            ai.attack_payloads_for_action(battle, sword, action)
            candidates = ai.build_attack_candidates(battle, sword, action, difficulty_profile('standard'))
            self.assertEqual(len(candidates), trigger['candidates'])
            for candidate in candidates:
                battle.build_queued_action(candidate.payload)

            wall, cpu = perf_counter(), process_time()
            chosen, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
            samples.append([(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000])
            self.assertEqual(chosen, expected)
            self.assertCountEqual(battle.build_queued_action(chosen).target_unit_ids, expected_defeated)
            battle.perform_action(chosen)
            self.settle(battle)
            self.assertTrue(all(unit_id not in battle.units for unit_id in expected_defeated))
            self.assertEqual((sword.attacks_used, owner.attacks_used, owner.turn_ready), (1, 0, False))

        atomic_json(Path('trigger.json'), trigger | dict(
            input_sha256=metadata['input_sha256'], baseline=spec['response_baseline']))
