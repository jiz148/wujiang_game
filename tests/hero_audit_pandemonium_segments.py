"""R187's one weather draw across separate engine chain windows."""

from pathlib import Path

from hero_audit_pandemonium_attempts import PandemoniumAttemptsAudit
from wujiang.tactical.heroes.mechanics.inner_dimension import InnerDimensionSwordStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class PandemoniumSegmentAudit(PandemoniumAttemptsAudit):
    def separately_resolved_attack_segments_share_one_final_weather_draw(self):
        actor, first, second = [create_hero(code, side) for code, side in (
            ('excel_r187', 1), ('bard', 2), ('bard', 2))]
        board = self.make_board([(actor, 5, 5), (first, 6, 5), (second, 6, 6)], (actor, first))
        for target in (first, second):
            self.prepare(target, hp=3, defense=5, mana=1)
        self.weather(board, actor)
        # Reuse the existing independent-window status only in this test.
        actor.add_status(InnerDimensionSwordStatus())
        attack = self.strike(actor, first)
        with self.weather_draws([0.1]) as draws:
            board.perform_action(attack)
            self.assert_reaction_available(board, first, 'protection')
            first_declared = board.pending_chain.queued_action
            self.assertEqual(first_declared.target_unit_ids, [first.unit_id])
            self.assertEqual((len(draws), first.current_hp, second.current_hp), (0, 3, 3))
            for _ in range(6):
                if board.pending_chain is None or board.pending_chain.queued_action.target_unit_ids != [first.unit_id]:
                    break
                board.perform_action(dict(type='chain_skip'))
            self.assert_reaction_available(board, second, 'protection')
            second_declared = board.pending_chain.queued_action
            self.assertEqual(second_declared.target_unit_ids, [second.unit_id])
            declarations = [queued.payload['declaration_id'] for queued in (first_declared, second_declared)]
            self.assertEqual(declarations[0], declarations[1])
            self.assertEqual((len(draws), actor.attacks_used, first.current_hp, second.current_hp),
                             (0, 1, 2, 3))
            self.settle(board)
            self.assertEqual((len(draws), self.budget(actor), first.current_hp, second.current_hp),
                             (1, (1, 2, 1), 2, 2))
        atomic_json(Path('outcome.json'), dict(attack=attack, separate_recipients=[first.unit_id, second.unit_id],
                    same_declaration=declarations[0], draws_after_first=0, draws_after_both=1, weather_draws=draws,
                    hp_after_first=(2, 3), hp_after_both=(2, 2), attack_budget=self.budget(actor)))