"""Same-board AI and real actions for R199's hormone reserve boundaries."""

import json
from pathlib import Path

from hero_audit_proud_ogre_choices import Position, ProudOgreChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer


class OgreHormoneReserve(ProudOgreChoices):
    def reserve_board(self, enemy_cell, start_mana, label):
        owner, enemy = create_hero('excel_r199', 1), create_hero('bard', 2)
        board = self.board([(owner, 1, 4), (enemy, enemy_cell.x, enemy_cell.y)], (owner, enemy))
        owner.current_mana = start_mana
        enemy.current_hp, enemy.current_mana, enemy.base_stats.defense = 0.125, 0, 1
        chain_cells = [Position(x, 4).to_dict() for x in range(2, 7)]
        self.play(board, self.skill(owner, 'chain_pull', cells=chain_cells))
        self.play(board, self.skill(owner, 'fly_leap', x=4, y=4))
        self.assertEqual((owner.position, owner.normal_move_actions_used, owner.current_mana, enemy.position),
                         (Position(4, 4), 0, start_mana - 1.5, enemy_cell))
        self.assertTrue(all(owner.get_skill(code).uses_this_turn == 1 for code in ('chain_pull', 'fly_leap')))
        self.assertTrue(owner.get_skill('ogre_hormone').can_use(board, owner)[0])
        self.save_board(board, owner, label)
        info = json.loads(Path('opportunity.json').read_text(encoding='utf-8'))
        return board, owner, enemy, info['input_sha256']

    def without_hormone(self, world, source):
        reports = []
        with prediction_observer(reports.append):
            action = self.chosen(world)
        relevant = [row for report in reports for row in report['candidates'] if row['actor'] == source.unit_id]
        self.assertTrue(relevant)
        scores = [item['score'] for row in relevant for item in row['actions']
                  if item['payload'].get('skill_code') == 'ogre_hormone']
        self.assertFalse(any(score > 0 for score in scores))
        self.assertNotEqual(action.get('skill_code'), 'ogre_hormone')
        return action, scores

    def already_in_range_and_unaffordable_followup_both_hold_hormone(self):
        near, owner, enemy, near_hash = self.reserve_board(
            Position(5, 5), 5, '飞跃和锁链已经结算，敌将就在范1。普通攻击无需激素。')
        self.assertTrue(near.unit_target_in_range_and_line(owner, enemy, owner.targeting_range()))
        self.assertEqual(owner.current_mana, 3.5)
        manual_hit = self.attack(owner, enemy)
        self.play(near, manual_hit)
        self.assertNotIn(enemy.unit_id, near.units)
        self.assertEqual((owner.attacks_used, owner.get_skill('ogre_hormone').uses_this_turn), (1, 0))
        near_trial = self.restore()
        source = near_trial.get_unit(owner.unit_id)
        actual_hit, near_scores = self.without_hormone(near_trial, source)
        self.assertEqual((actual_hit.get('type'), actual_hit.get('unit_id'), actual_hit.get('target_unit_id')),
                         ('attack', owner.unit_id, enemy.unit_id))
        self.play(near_trial, actual_hit)
        self.assertNotIn(enemy.unit_id, near_trial.units)
        self.assertEqual((source.stat('speed'), source.get_skill('ogre_hormone').uses_this_turn), (3, 0))
        near_result = dict(input_sha256=near_hash, manual=manual_hit, standard=actual_hit,
                           enemy_defeated=enemy.unit_id, hormone_candidate_scores=near_scores)

        low, owner, enemy, low_hash = self.reserve_board(
            Position(10, 6), 4.25, '同一布阵方式，敌将距6且只剩2.75魔。允许手动激素但之后付不起穿刺。')
        self.assertEqual(low.distance_between_units(owner, enemy), 6)
        affordable = self.move(owner, Position(7, 6))
        self.play(low, affordable)
        self.assertEqual((owner.current_mana, low.distance_between_units(owner, enemy)), (2.75, 3))
        self.assertEqual(owner.get_skill('ogre_hormone').uses_this_turn, 0)

        spent = self.restore()
        source, target = spent.get_unit(owner.unit_id), spent.get_unit(enemy.unit_id)
        hormone = self.skill(source, 'ogre_hormone')
        self.play(spent, hormone)
        self.assertEqual((source.current_mana, source.normal_move_distance()), (1.25, 4))
        extension = self.move(source, Position(8, 6))
        self.play(spent, extension)
        self.assertEqual(spent.distance_between_units(source, target), 2)
        self.assertFalse(spent.unit_target_in_range_and_line(source, target, source.targeting_range()))
        pattern = [Position(9, 6).to_dict(), Position(10, 6).to_dict()]
        strike = self.skill(source, 'pierce', cells=pattern)
        pierce = source.get_skill('pierce')
        self.assertTrue(any(target.position in cells for cells in pierce.patterns(spent, source)))
        ok, reason = pierce.can_use(spent, source, strike)
        self.assertFalse(ok)
        self.assertIn('魔', reason)
        with self.assertRaises(core.ActionError):
            spent.perform_action(strike)
        self.assertEqual((target.current_hp, source.current_mana, pierce.uses_this_turn), (0.125, 1.25, 0))

        low_trial = self.restore()
        source = low_trial.get_unit(owner.unit_id)
        actual_move, low_scores = self.without_hormone(low_trial, source)
        self.evidence(adjacent=near_result, insufficient=dict(
            input_sha256=low_hash, manual_advance=affordable, manual_hormone=hormone,
            manual_extended_move=extension, rejected_pierce=strike, reject_reason=reason,
            standard=actual_move, hormone_candidate_scores=low_scores))
        self.assertEqual((actual_move.get('type'), actual_move.get('unit_id')), ('move', owner.unit_id))
        self.play(low_trial, actual_move)
        remaining_distance = low_trial.distance_between_units(source, low_trial.get_unit(enemy.unit_id))
        self.assertLess(remaining_distance, 6)
        self.assertEqual((source.current_mana, source.stat('speed'), source.get_skill('ogre_hormone').uses_this_turn),
                         (2.75, 3, 0))
        self.evidence(adjacent=near_result, insufficient=dict(
            input_sha256=low_hash, manual_advance=affordable, manual_hormone=hormone,
            manual_extended_move=extension, rejected_pierce=strike, reject_reason=reason,
            standard=actual_move, hormone_candidate_scores=low_scores,
            standard_result=dict(mana=2.75, enemy_distance=remaining_distance, hormone_uses=0)))
