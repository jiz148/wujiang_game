"""Compare end-dash scores with one fresh baseline per legal route."""

import random
import sys
from unittest.mock import patch

from hero_audit_lucun_wall_choices import LucunChoices, create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms import ai_decisions


class UesugiDashScores(LucunChoices):
    def route_scoring_matches_an_independent_baseline_per_candidate(self):
        actor = create_hero('excel_r215', 1)
        first, second = [create_hero('excel_r164', 2) for _ in range(2)]
        north, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(actor, 6, 6), (first, 8, 6), (second, 10, 6),
                            (north, 6, 3), (reserve, 15, 11)], (actor, first, second, north, reserve))
        for target in (first, second, north):
            target.current_hp, target.base_stats.defense = 0.5, 3
        first.current_mana = second.current_mana = 0.5
        north.current_mana = reserve.current_mana = 0
        board.perform_action(dict(type='end_turn'))
        self.assertEqual(board.pending_damage_choice['kind'], 'end_dash')
        original_options = list(board.pending_damage_choice['options'])
        self.save_board(board, actor, '8个实际轮末候选。同一棋局比较共享一次初始棋局评分与每条路独立重新读取初始棋局。')

        damage_score = ai_decisions.uesugi_damage_score
        direct_chooser = ai._AI_DECISION_COORDINATOR.choose_uesugi_end_dash_action.__func__.__code__

        def captured(world):
            before = (random.getstate(), world.chess_rng.getstate())
            hits = {}
            owner = world.get_unit(actor.unit_id)
            original_cell = owner.position

            def delta(source, snapshot):
                caller = sys._getframe(1).f_code
                result = damage_score(source, snapshot)
                if caller is direct_chooser:
                    hits[source.position] = result
                return result

            with patch.object(ai_decisions, 'uesugi_damage_score', delta):
                chosen = ai.choose_damage_choice_action(world)
            self.assertEqual((random.getstate(), world.chess_rng.getstate()), before)
            self.assertEqual(owner.position, original_cell)
            return chosen, {f'{cell.x},{cell.y}': loss for cell, loss in hits.items()}

        standard, grouped = captured(board)
        independent = {}
        for label in original_options:
            if label == 'decline':
                continue
            restored = self.restore()
            restored.pending_damage_choice['options'] = [label]
            _, row = captured(restored)
            self.assertEqual(list(row), [label])
            independent.update(row)
        self.assertEqual(list(grouped), list(independent))
        self.assertEqual(grouped, independent)
        self.assertEqual(grouped['12,6'], 0)
        self.assertEqual(grouped['6,0'], 140)
        ranked = sorted([('decline', 0.0), *grouped.items()], key=lambda row: row[1], reverse=True)
        self.assertEqual(standard['target_unit_id'], ranked[0][0])
        self.play(board, standard)
        self.assertNotIn(north.unit_id, board.units)
        self.evidence(exact_route_scores=grouped, exact_independent_scores=independent, score_order=ranked,
                      accepted=standard, actual_north_killed=True)
