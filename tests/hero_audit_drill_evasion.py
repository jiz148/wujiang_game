"""R043: ordinary Evasion can leave the frozen ambush grid while still in range."""

from pathlib import Path

from hero_audit_drill_phases import DrillPhaseAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DrillEvasionAudit(DrillPhaseAudit):
    def third_turn_ambush_does_not_pursue_a_real_in_range_evasion(self):
        replays = []
        origin, target_cell, evade_cell = (core.Position(*xy) for xy in ((2, 2), (4, 2), (4, 3)))
        for evade in (False, True):
            with self.subTest(evade=evade):
                rat = create_hero('excel_r043', 1)
                target = create_hero('dark_human', 2)
                board = self.small_board([(rat, origin.x, origin.y), (target, target_cell.x, target_cell.y)],
                                         (rat, target))
                target.max_health = target.current_hp = 3
                target.base_stats.defense = 1
                self.start_burrow(board, rat)
                for index, destination in enumerate((core.Position(7, 2), origin), start=1):
                    self.drill_to(board, rat, destination, index)
                    self.assertIs(board.current_turn_unit(), target)
                    board.perform_action(dict(type='end_turn'))
                prompt = board.pending_damage_choice
                self.assertEqual((prompt['kind'], prompt['options']), ('required_unit_selection', [target.unit_id]))
                board.perform_action(self.choice(rat, target.unit_id))
                window = board.pending_chain
                self.assertIsNotNone(window)
                self.assertEqual((window.current_unit_id(), window.queued_action.payload['effect_code']),
                                 (target.unit_id, 'drill_assault'))
                self.assertEqual(window.queued_action.target_unit_ids, [target.unit_id])
                self.assertIn('evasion', {action.action_code for action in window.options_by_unit[target.unit_id]})
                frozen = [cell.to_dict() for cell in window.queued_action.target_cells]
                hp, mp = target.current_hp, target.current_mana
                evasion = dict(type='chain_react', action_code='evasion', unit_id=target.unit_id, **evade_cell.to_dict())
                plan = evasion if evade else {'type': 'chain_skip'}
                board.perform_action(plan)
                landing = self.wait_for_choice(board)
                landing_options = list(landing['options']) if landing else []
                if landing:
                    self.assertEqual(landing['kind'], 'required_placement')
                    self.assertIn('3,2', landing_options)
                    self.play(board, self.choice(rat, '3,2'))
                row = dict(reacted=evade, chosen_reaction=plan, original_grid=target_cell.to_dict(),
                           queued_grids=frozen, target_before_hp=hp, target_after_hp=target.current_hp,
                           target_before_mana=mp, target_after_mana=target.current_mana,
                           actual_target_position=target.position.to_dict(), target_still_in_initial_7x7=
                           origin.distance_to(target.position) <= 3,
                           landing_options=landing_options, rat_after_position=rat.position.to_dict(),
                           evasion_uses=target.get_skill('evasion').uses_this_battle)
                replays.append(row)
                atomic_json(Path('outcome.json'), dict(replays=replays))
                self.assertFalse(rat.has_status(self.status_name))
                if evade:
                    self.assertEqual((target.position, target.get_skill('evasion').uses_this_battle), (evade_cell, 1))
                    self.assertEqual(target.current_mana, mp - 0.5)
                    self.assertLessEqual(origin.distance_to(target.position), 3)
                    self.assertEqual(target.current_hp, hp)
                    self.assertEqual((landing_options, rat.position), ([], origin))
                else:
                    self.assertEqual(target.position, target_cell)
                    self.assertEqual(target.current_hp, hp - 1)
                    self.assertEqual(rat.position, core.Position(3, 2))
        self.assertEqual([row['queued_grids'] for row in replays], [[target_cell.to_dict()]] * 2)
