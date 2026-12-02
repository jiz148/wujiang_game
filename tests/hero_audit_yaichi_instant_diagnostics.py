"""Inspect the direct instant chooser at the signed R180 rescue position."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_yaichi_mobility import YaichiMobilityAudit
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class YaichiInstantDiagnostics(YaichiMobilityAudit):
    def record_direct_instant_candidates(self):
        board, actor, enemy, ally = self.escape_board()
        entry = next(action for action in board.action_snapshot_for(actor)['actions']
                     if action.get('code') == self.teleport)
        skill = actor.get_skill(self.teleport)
        sample_wall, sample_cpu = perf_counter(), process_time()
        candidates = ai.build_skill_candidates(board, actor, entry, ai.difficulty_profile('standard'), instant_only=True)
        elapsed = [(perf_counter() - sample_wall) * 1000, (process_time() - sample_cpu) * 1000]
        offered = [{'action': candidate.payload, 'score': candidate.score} for candidate in candidates]
        direct = self.skill(actor, self.teleport, x=14, y=2)
        atomic_json(Path('outcome.json'), dict(available=entry['available'], timing=entry['timing'],
                    candidates=offered, direct=direct, direct_value=skill.ai_payload_value(board, actor, direct),
                    active=enemy.unit_id, elapsed_wall_cpu_ms=elapsed, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed']))
        self.assertIn(actor, board.instant_action_units_for_player(actor.player_id))
        self.assertEqual(board.build_queued_action(direct).speed, 3)
