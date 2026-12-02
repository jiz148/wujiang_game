"""Signed standard-AI targeting when a ward would stop the Eye's bind."""

from pathlib import Path

from hero_audit_iro_eye_choices import IroEyeChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class IroEyeTargeting(IroEyeChoices):
    def standard_binds_a_mobile_target_instead_of_breaking_the_ward_shield(self):
        actor, ward, mobile = (create_hero(code, side) for code, side in (
            ('excel_r181', 1), ('excel_r028', 2), ('excel_r174', 2)))
        board = self.allied_board(actor, [(actor, 2, 4), (ward, 9, 4), (mobile, 2, 11)],
                                  (actor, mobile, ward))
        actor.current_mana, ward.current_mana, mobile.current_mana = 0, 0, 2
        ward.shields = 1
        self.assertTrue(any(part.ignores_incoming_piercing for part in ward.iter_components()))
        self.assertEqual((board.distance_between_units(actor, ward), board.distance_between_units(actor, mobile)), (7, 7))
        eye = actor.get_skill(self.code)
        self.assertCountEqual(eye.preview(board, actor)['target_unit_ids'], [ward.unit_id, mobile.unit_id])
        self.save_board(board, actor, '同范两名机动敌将。飞王有普通盾和真实免破魔；千年蝎可被锁住正规飞跃。')

        control = self.restore()
        free = control.get_unit(mobile.unit_id)
        leap = self.skill(free, 'fly_leap', x=2, y=8)
        self.advance(control, free)
        self.play(control, leap)
        self.assertEqual(free.position, core.Position(2, 8))

        def settle_cast(trial, action):
            self.play(trial, action)
            protected, vulnerable = (trial.get_unit(unit.unit_id) for unit in (ward, mobile))
            status = vulnerable.get_status(self.bind)
            return dict(action=action, ward_shields=protected.total_shields(),
                        ward_bound=protected.has_status(self.bind), mobile_duration=status.duration if status else 0)

        observed = {}
        observed['ward_control'] = settle_cast(board, self.eye(actor, ward))
        self.assertEqual((observed['ward_control']['ward_shields'], observed['ward_control']['ward_bound'],
                          observed['ward_control']['mobile_duration']), (0, False, 0))
        manual = self.restore()
        hand_actor, hand_target = (manual.get_unit(unit.unit_id) for unit in (actor, mobile))
        observed['mobile_control'] = settle_cast(manual, self.eye(hand_actor, hand_target))
        self.assertEqual((observed['mobile_control']['ward_shields'], observed['mobile_control']['ward_bound'],
                          observed['mobile_control']['mobile_duration']), (1, False, 3))
        self.advance(manual, hand_target)
        with self.assertRaises(core.ActionError):
            manual.perform_action(leap)

        trial = self.restore()
        selected, _ = ai.choose_turn_bundle_action(trial, trial.current_turn_bundle_units(), 'standard')
        observed['standard_choice'] = selected
        atomic_json(Path('outcome.json'), observed)
        observed['standard_result'] = settle_cast(trial, selected)
        atomic_json(Path('outcome.json'), observed)
        self.assertEqual((selected.get('skill_code'), selected.get('target_unit_id')), (self.code, mobile.unit_id))
        self.assertEqual((observed['standard_result']['ward_shields'], observed['standard_result']['ward_bound'],
                          observed['standard_result']['mobile_duration']), (1, False, 3))
        actual = trial.get_unit(mobile.unit_id)
        self.advance(trial, actual)
        with self.assertRaises(core.ActionError):
            trial.perform_action(leap)
        self.assertEqual((actual.position, actual.current_mana), (core.Position(2, 11), 2))
