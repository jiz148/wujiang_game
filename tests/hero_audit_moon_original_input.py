"""Authenticate the historical R069 timeout board before approved remeasurement."""

import gzip
import json
from hashlib import sha256
from pathlib import Path
import unittest

from wujiang.tools.ai_stress import atomic_json
from wujiang.tools.ai_stress_state import loads


class MoonOriginalInput(unittest.TestCase):
    def retain_signed_machine_gun_timeout_board(self):
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        source = 'cases/ceeadbee138248889a385bc78e16310e'
        state = json.loads((root / 'heroes/excel_r069.json').read_text(encoding='utf-8'))
        entry = next(entry for entry in state['attempts'] if entry['directory'] == source)
        receipt = (root / source / 'audit.json').read_bytes()
        self.assertEqual(sha256(receipt).hexdigest(), entry['audit_sha256'])
        packet = json.loads(receipt)
        request = packet['request']
        self.assertEqual((request['hero'], request['skill'], request['scenario'], request['seed'], request['units']),
                         ('excel_r069', 'machine_gun', 'mixed-open', 17, 30))
        self.assertEqual(packet['result']['status'], 'timeout')
        self.assertEqual(packet['worker_limits'], {'cpu_percent': 5, 'memory_mb': 768})
        frozen = (root / source / 'input.pkl.gz').read_bytes()
        self.assertEqual(sha256(frozen).hexdigest(), packet['artifacts']['input.pkl.gz'])
        raw = gzip.decompress(frozen)
        digest = sha256(raw).hexdigest()
        self.assertEqual(digest, request['original_input_sha256'])
        board, actor_id, details, _, _ = loads(raw)
        actor = board.get_unit(actor_id)
        self.assertEqual((actor.hero_code, len(board.all_units()), details['actual_units']), ('excel_r069', 33, 33))
        Path('opportunity.pkl.gz').write_bytes(frozen)
        atomic_json(Path('opportunity.json'), dict(input_sha256=digest, requested_units=30, actual_units=33, seed=17,
                    historical_case=source, layout='原机枪超时的同一签名输入，保留原33单位和随机状态'))
