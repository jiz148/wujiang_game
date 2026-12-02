"""Compare the approved machine-gun shortlist on the signed original input."""

import gzip
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_laser_dragon import LaserDragonAudit
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class LaserDragonReplay(LaserDragonAudit):
    def same_board_legal_then_ranked(self):
        evidence_root = Path(__file__).resolve().parents[1] / 'reports/hero-rule-audit/current'
        case = evidence_root / self.audit_spec['signed_case']
        shot = evidence_root / self.audit_spec['baseline_shot']
        raw = gzip.decompress((case / 'opportunity.pkl.gz').read_bytes())
        opportunity = json.loads((case / 'opportunity.json').read_text(encoding='utf-8'))
        self.assertEqual(hashlib.sha256(raw).hexdigest(), opportunity['input_sha256'])
        battle = CatChoiceAudit.restore(raw)
        actor = battle.current_turn_unit()
        action = next(action for action in battle.action_snapshot_for(actor)['actions']
                      if action.get('code') == 'machine_gun')
        before = json.loads((case / 'legal.json').read_text(encoding='utf-8'))
        payloads = ai.skill_payloads_for_action(battle, actor, action)
        legal_before_filter = [payload for payload in payloads if ai.payload_is_legal(battle, payload)]
        self.assertEqual(legal_before_filter, before['legal'])
        checked = set()
        legal_check = ai.payload_is_legal

        def record_check(board, payload):
            checked.add(repr(payload))
            return legal_check(board, payload)

        with patch.object(ai, 'payload_is_legal', side_effect=record_check):
            choices = ai.build_skill_candidates(battle, actor, action, ai.difficulty_profile('standard'), instant_only=False)
        self.assertEqual(checked, {repr(payload) for payload in payloads})
        self.assertGreater(len(choices), 0)
        self.assertLessEqual(len(choices), 4)
        chosen = max(choices, key=lambda candidate: candidate.score)
        baseline = json.loads((shot / 'audit.json').read_text(encoding='utf-8'))['result']['observed']['best_candidate']
        atomic_json(Path('outcome.json'), dict(legal_count=len(legal_before_filter), checks=len(checked),
            evaluated=len(choices), before=baseline, after=dict(payload=chosen.payload, score=chosen.score)))
        self.assertEqual(chosen.payload, baseline['payload'])
        self.assertEqual(chosen.score, baseline['score'])
        targets = [battle.unit_at(cell) for cell in actor.get_skill('machine_gun').chosen_line(battle, actor, chosen.payload)]
        self.assertTrue(all(target is not None for target in targets))
        battle.perform_action(chosen.payload)
        self.settle(battle)
        self.assertTrue(all(not target.alive for target in targets))
