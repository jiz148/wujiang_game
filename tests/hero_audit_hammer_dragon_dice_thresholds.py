"""R203 compares guaranteed ranged-area kills with a five-shield d6 threshold."""

import random

from hero_audit_hammer_dragon_choices import HammerDragonChoices, create_hero
from wujiang.tactical.prediction import prediction_observer


class HammerDragonDiceThresholds(HammerDragonChoices):
    def standard_prefers_guaranteed_two_kills_to_low_yield_dice_through_five_shields(self):
        owner = create_hero('excel_r203', 1)
        warded = [create_hero('bard', 2) for _ in range(2)]
        exposed = [create_hero('bard', 2) for _ in range(2)]
        pieces = [(owner, 5, 5), (warded[0], 4, 5), (warded[1], 5, 4),
                  (exposed[0], 7, 5), (exposed[1], 7, 6)]
        board = self.board(pieces, (owner, *warded, *exposed))
        owner.current_mana = 0
        owner.cannot_move = True
        for unit in (*warded, *exposed):
            unit.current_mana = 0
        for unit in warded:
            unit.shields = 5
            unit.current_hp = unit.max_health = 6
            unit.base_stats.defense = 3
        for unit in exposed:
            unit.current_hp = 0.25
            unit.base_stats.defense = 4

        smash = self.skill(owner, 'drsmash')
        east = self.square(owner, 6, 5)
        self.assertCountEqual(board.build_queued_action(smash).target_unit_ids, [unit.unit_id for unit in warded])
        self.assertCountEqual(board.build_queued_action(east).target_unit_ids, [unit.unit_id for unit in exposed])
        self.save_board(board, owner, '两名邻身敌各有5盾，骰1至5均不扣血；两名范围外敌可由2×2稳定双杀。')

        def kill_pair(world, choice):
            self.assertEqual((choice.get('type'), choice.get('unit_id')), ('attack', owner.unit_id))
            self.play(world, choice)
            self.assertTrue(all(unit.unit_id not in world.units for unit in exposed))
            self.assertEqual([(world.get_unit(unit.unit_id).current_hp, world.get_unit(unit.unit_id).total_shields())
                              for unit in warded], [(6, 5), (6, 5)])
            return dict(defeated=[unit.unit_id for unit in exposed], untouched_warded_hp=[6, 6])

        manual = kill_pair(board, east)
        outcomes = []
        for face in range(1, 7):
            seed = next(value for value in range(64) if random.Random(value).randint(1, 6) == face)
            sample = self.restore()
            log_start = len(sample.logs)
            random.seed(seed)
            self.play(sample, smash)
            self.assertTrue(any(f'DRSMASH掷出 {face}' in item for item in sample.logs[log_start:]))
            actual = [sample.get_unit(unit.unit_id) for unit in warded]
            hp = [unit.current_hp for unit in actual]
            shields = [unit.total_shields() for unit in actual]
            self.assertEqual((hp, shields), ([6 - max(0, face - 5)] * 2, [max(0, 5 - face)] * 2))
            self.assertTrue(all(sample.get_unit(unit.unit_id).current_hp == 0.25 for unit in exposed))
            outcomes.append(dict(die=face, seed=seed, hp=hp, shields=shields))
        nominal_average = sum(12 - sum(row['hp']) for row in outcomes) / 6
        self.assertAlmostEqual(nominal_average, 1 / 3)

        standard = self.restore()
        actor = standard.get_unit(owner.unit_id)
        skill_score = actor.get_skill('drsmash').ai_payload_value(standard, actor, smash)
        observed = []
        with prediction_observer(observed.append):
            selected = self.choose(standard)
        reports = [row for report in observed for row in report['candidates'] if row['actor'] == actor.unit_id]
        scores = [item for item in reports[-1]['actions']
                  if item['payload'].get('skill_code') == 'drsmash' or item['payload'].get('cells') == east['cells']]
        record = dict(manual=east, manual_result=manual, die_outcomes=outcomes, expected_total_smash_hp_loss=nominal_average,
                      live_smash_skill_score=skill_score, complete_candidate_values=scores, standard=selected)
        self.evidence(**record)
        outcome = kill_pair(standard, selected)
        self.assertEqual(outcome, manual)
        self.evidence(**record, standard_result=outcome)
