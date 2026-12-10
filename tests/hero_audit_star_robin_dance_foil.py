"""R202 avoid wasting all three Judgment strikes on a real defense status."""

import random

from hero_audit_star_robin_choices import Position, StarRobinChoices, create_hero


class StarRobinDanceFoil(StarRobinChoices):
    def standard_judgment_prefers_two_reachable_kills_to_active_sword_dance_immunity(self):
        robin = create_hero('excel_r202', 1)
        dancer = create_hero('excel_r256', 2)
        first, second = [create_hero('bard', 2) for _ in range(2)]
        pieces = [(robin, 12, 5), (dancer, 4, 5), (first, 7, 5), (second, 8, 6)]
        board = self.board(pieces, (dancer, robin, first, second))
        self.assertIs(board.current_turn_unit(), dancer)
        dancer.current_mana = 0.5
        dancer.current_hp = dancer.max_health = 4
        # The sword fighter's own -1 attack-power adjustment still leaves
        # unblocked attacks damaging in the no-Dance control.
        dancer.base_stats.defense = 1
        for foe in (first, second):
            foe.current_hp = 0.75
            foe.base_stats.defense = 4
            foe.current_mana = 0

        dance = self.skill(dancer, 'shield_sword_dance')
        self.play(board, dance)
        status_name = '剑舞下回合近战免伤'
        self.assertFalse(dancer.get_status(status_name).active)
        self.assertEqual(dancer.current_mana, 0)
        self.advance(board, robin)
        self.assertTrue(dancer.get_status(status_name).active)
        robin.base_stats.speed = 7
        self.play(board, dict(type='move', unit_id=robin.unit_id, x=5, y=5))
        self.assertEqual(robin.position, Position(5, 5))
        robin.current_mana = 0
        robin.cannot_move = True

        status_foil = self.star(robin, Position(3, 5))
        good = self.star(robin, Position(6, 5))
        ordinary = self.square(robin, Position(6, 5))
        code = 'star_judgement'
        self.assertEqual(board.build_queued_action(status_foil).target_unit_ids, [dancer.unit_id])
        self.assertCountEqual(board.build_queued_action(good).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, robin, '真实剑舞的下一武将回合，西方近战免伤，东侧两敌恰可被三段制裁击破。')

        protected = self.restore()
        random.seed(0)
        self.play(protected, status_foil)
        self.assertEqual((protected.get_unit(dancer.unit_id).current_hp,
                          protected.get_unit(robin.unit_id).get_skill(code).uses_this_battle), (4, 1))

        expired = self.restore()
        self.advance(expired, expired.get_unit(robin.unit_id))
        self.assertIsNone(expired.get_unit(dancer.unit_id).get_status(status_name))
        random.seed(0)
        self.play(expired, status_foil)
        expired_hp = expired.get_unit(dancer.unit_id).current_hp
        self.assertLess(expired_hp, 4)

        single = self.restore()
        self.play(single, ordinary)
        self.assertEqual([single.get_unit(foe.unit_id).current_hp for foe in (first, second)], [0.5, 0.5])

        def resolve(world, action):
            source = world.get_unit(robin.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.play(world, action)
            self.assertTrue(all(foe.unit_id not in world.units for foe in (first, second)))
            return dict(dancer_hp=world.get_unit(dancer.unit_id).current_hp, defeated=[first.unit_id, second.unit_id],
                        judgment_uses=source.get_skill(code).uses_this_battle)

        expected = resolve(board, good)
        trial = self.restore()
        skill = trial.get_unit(robin.unit_id).get_skill(code)
        scores = [skill.ai_payload_value(trial, trial.get_unit(robin.unit_id), action)
                  for action in (status_foil, good)]
        picked = self.choose(trial)
        self.evidence(dance=dance, wasted=status_foil, protected_hp=4, expired_hp=expired_hp, manual=good,
                      manual_result=expected, current_formula_scores=dict(west=scores[0], east=scores[1]),
                      standard=picked)
        actual = resolve(trial, picked)
        self.assertEqual(actual, expected)

        shielded_control = self.restore()
        shielded_dancer = shielded_control.get_unit(dancer.unit_id)
        shielded_dancer.shields = 1
        self.play(shielded_control, status_foil)
        self.assertEqual((shielded_dancer.current_hp, shielded_dancer.total_shields()), (4, 0))
        shielded_trial = self.restore()
        shielded_trial.get_unit(dancer.unit_id).shields = 1
        shielded_pick = self.choose(shielded_trial)
        self.evidence(dance=dance, wasted=status_foil, protected_hp=4, expired_hp=expired_hp, manual=good,
                      manual_result=expected, current_formula_scores=dict(west=scores[0], east=scores[1]),
                      standard=picked, standard_result=actual, shielded_standard=shielded_pick)
        shielded_outcome = resolve(shielded_trial, shielded_pick)
        self.assertEqual(shielded_outcome, expected)
        self.assertEqual(shielded_trial.get_unit(dancer.unit_id).total_shields(), 1)
        self.evidence(dance=dance, wasted=status_foil, protected_hp=4, expired_hp=expired_hp, manual=good,
                      manual_result=expected, current_formula_scores=dict(west=scores[0], east=scores[1]),
                      standard=picked, standard_result=actual, shielded_standard=shielded_pick,
                      shielded_result=shielded_outcome)
