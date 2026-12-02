"""A skill-wide ban at the death prompt and Experiment's true expiry."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.heroes.registry import create_hero


class SirSharedBoundaries(GreatGodChoices):
    def substitute_obeys_skill_ban(self):
        sir, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r159', 1), ('elite_soldier', 1), ('bard', 2)))
        board = self.make_board([(sir, 4, 4), (ally, 7, 4), (enemy, 5, 4)], (sir, enemy, ally))
        enemy.base_stats.attack = 10
        sir.current_hp = 1
        board.perform_action(dict(type='skill', unit_id=sir.unit_id,
                                  skill_code='r159_story_break', option_code='skill'))
        self.settle(board)
        self.assertIn('Story Break', [field.name for field in board.field_effects])
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertIs(board.current_turn_unit(), enemy)
        board.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=sir.unit_id))
        self.settle(board)
        self.assertIsNone(board.pending_damage_choice)
        self.assertNotIn(sir.unit_id, board.units)
        self.assertIn(ally.unit_id, board.units)

    def experiment_expires_after_three_owner_ends(self):
        sir, scientist, enemy = (create_hero(code, side) for code, side in (
            ('excel_r159', 1), ('ellie', 1), ('bard', 2)))
        board = self.make_board([(scientist, 4, 3), (sir, 4, 4), (enemy, 9, 4)],
                                (scientist, sir, enemy))
        board.perform_action(dict(type='skill', unit_id=scientist.unit_id, skill_code='experiment',
                                  target_unit_id=sir.unit_id))
        self.settle(board)
        for remaining in (3, 2, 1):
            self.advance(board, sir)
            self.assertIn(sir.unit_id, board.units)
            self.assertEqual(sir.get_status('实验倒计时').duration, remaining)
        board.perform_action({'type': 'end_turn'})
        self.settle(board)
        self.assertNotIn(sir.unit_id, board.units)
        self.assertIn(sir, board.destroyed_units)
