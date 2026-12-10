"""Signed prompted choice traces used to compare actual tactical scoring."""

from pathlib import Path
from hashlib import sha256
import gzip
import json
import sys

from hero_audit_cat_choice import CatChoiceAudit
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class SpartacusChoiceDiagnostic(CatChoiceAudit):
    def inspect_placement_scores(self):
        root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        folder = root / self.audit_spec['diagnostic_baseline']
        signed = json.loads((folder / 'audit.json').read_bytes())
        saved = (folder / 'opportunity.pkl.gz').read_bytes()
        self.assertEqual(signed['artifacts']['opportunity.pkl.gz'], sha256(saved).hexdigest())
        board = self.restore(gzip.decompress(saved))
        collected = []

        def record(frame, event, result):
            if event != 'return':
                return
            name = frame.f_code.co_name
            if name == 'placement_attack_value' and frame.f_globals.get('__name__', '').endswith('.spartacus'):
                ally = frame.f_locals['ally']
                collected.append(dict(function=name, ally=ally.unit_id,
                                      position=ally.position.to_dict() if ally.position else None, result=result))
            elif name == 'outcome' and frame.f_globals.get('__name__', '').endswith('.ai_decisions'):
                values = frame.f_locals
                before = values.get('original_geometry', {})
                after = values.get('geometry', {})
                collected.append(dict(function=name, choice=values.get('choice'), score=values.get('score'),
                                      defeated=values.get('defeated_allies'), result=result,
                                      affected=sorted(values.get('affected', ())),
                                      full_positions=sorted(values.get('after_position', ())),
                                      changed_geometry=sorted(key for key in before.keys() | after.keys()
                                                              if before.get(key) != after.get(key))))

        previous = sys.getprofile()
        sys.setprofile(record)
        try:
            choice = ai.choose_damage_choice_action(board)
        finally:
            sys.setprofile(previous)
        atomic_json(Path('outcome.json'), dict(choice=choice, scores=collected))
        self.assertTrue(collected)
