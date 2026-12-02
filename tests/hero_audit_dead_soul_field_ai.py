"""R160 饿魂回溯在持续裂变内的标准 AI 使用与保留对照。"""

import gzip
from pathlib import Path

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_dead_soul_rewind import BASE_STATS, REWIND, SACRIFICE, DeadSoulRewindAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.earthquake_giant import QuakeFissureField
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class DeadSoulFieldAIAudit(DeadSoulRewindAudit):
    def rewind_declines_if_only_live_field_reduces_speed(self):
        self.compare_field_choice(sacrifice_speed=False, expected_choice='decline')

    def rewind_uses_if_sacrifice_is_rewindable_under_live_field(self):
        self.compare_field_choice(sacrifice_speed=True, expected_choice='use')

    def compare_field_choice(self, *, sacrifice_speed, expected_choice):
        actor = create_hero('excel_r160', 1)
        giant = create_hero('excel_r105', 2)
        battle = self.make_board([(actor, 5, 4), (giant, 8, 5)], (actor, giant))
        self.assertEqual(self.stats(actor), BASE_STATS)
        initial_move = dict(type='move', unit_id=actor.unit_id, x=5, y=5)
        battle.perform_action(initial_move)
        self.settle(battle)
        self.assertEqual((actor.position, actor.normal_move_actions_used), (core.Position(5, 5), 1))
        payment = None
        if sacrifice_speed:
            payment = dict(type='skill', unit_id=actor.unit_id, skill_code=SACRIFICE, option_code='speed|move')
            battle.perform_action(payment)
            self.settle(battle)
            self.assertEqual((actor.stat('speed'), actor.normal_move_actions_used), (3, 0))
        self.end_without_choice(battle, giant)

        field_cast = dict(type='skill', unit_id=giant.unit_id, skill_code='quake_fissure')
        battle.perform_action(field_cast)
        self.settle(battle)
        field = next(effect for effect in battle.field_effects if isinstance(effect, QuakeFissureField))
        self.assertTrue(field.affects(battle, actor))
        self.assertEqual(actor.get_skill(SACRIFICE).uses_this_battle, int(sacrifice_speed))
        self.assertEqual(self.stats(actor), (4, 3, 1 if sacrifice_speed else 2, 2))
        prompt = self.rewind_prompt(battle, actor, giant)
        preceding = dict(stats=self.stats(actor), mana=actor.current_mana,
                         uses=actor.get_skill(REWIND).uses_this_battle, field=field.component_id)
        self.assertEqual(preceding['uses'], 0)
        label = '正式付1速，随后敌方施放持续裂变并结束回合' if sacrifice_speed else '只有裂变持续减速的真实敌轮末'
        self.save_board(battle, actor, label)

        def apply_and_exit(board, action):
            source = board.get_unit(actor.unit_id)
            active_field = next(effect for effect in board.field_effects if effect.component_id == field.component_id)
            board.perform_action(action)
            self.settle(board)
            self.assertIsNone(board.pending_damage_choice)
            self.assertIs(board.current_turn_unit(), source)
            inside = dict(stats=self.stats(source), mana=source.current_mana,
                          uses=source.get_skill(REWIND).uses_this_battle,
                          field_active=active_field in board.field_effects and active_field.affects(board, source))
            destination = core.Position(3, 5)
            reachable = board.reachable_positions(source, max_distance=source.normal_move_distance())
            exit_action, outside = None, None
            if destination in reachable:
                exit_action = dict(type='move', unit_id=source.unit_id, **destination.to_dict())
                board.perform_action(exit_action)
                self.settle(board)
                outside = dict(position=source.position.to_dict(), stats=self.stats(source), mana=source.current_mana,
                               field_present=active_field in board.field_effects,
                               field_affects=active_field.affects(board, source))
            return dict(action=action, inside=inside, exit_action=exit_action, outside=outside)

        manual = self.choice(actor, 'use')
        manual_result = apply_and_exit(battle, manual)
        standard = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        self.assertEqual(standard.pending_damage_choice['prompt_id'], prompt['prompt_id'])
        chosen = ai.choose_damage_choice_action(standard)
        standard_result = apply_and_exit(standard, chosen)
        atomic_json(Path('outcome.json'), dict(decision='SEM-R160-01', initial_move=initial_move,
                    sacrifice=payment, field_cast=field_cast, before=preceding,
                    manual=manual_result, standard=standard_result))

        self.assertEqual(chosen, self.choice(actor, expected_choice))
        inside = dict(stats=(4, 3, 2, 2), mana=preceding['mana'], uses=1, field_active=True)
        self.assertEqual(manual_result['inside'], inside)
        self.assertEqual(standard_result['inside'], dict(inside, uses=int(expected_choice == 'use')))
        outside = dict(position=dict(x=3, y=5), stats=BASE_STATS, mana=preceding['mana'],
                       field_present=True, field_affects=False)
        self.assertEqual(manual_result['outside'], outside)
        self.assertEqual(standard_result['outside'], outside)
