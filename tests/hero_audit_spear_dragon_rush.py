"""R204's actual two-step route and the once-per-body encounter rule."""

from unittest.mock import patch

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.heroes.registry import create_hero


class SpearDragonRush(BigStoneChoices):
    def board(self, pieces, order, *, reserved=0, background_side=1):
        board = super().board(pieces, order, reserved=reserved, background_side=background_side)
        board.fast_ai_simulation = False
        return board

    def coverage_from_separate_steps_does_not_stack_its_damage_bonus(self):
        spear, giant = create_hero('excel_r204', 1), create_hero('excel_r197', 2)
        giant.traits.clear()
        board = self.board([(spear, 4, 5), (giant, 6, 6)], (spear, giant), background_side=2)
        giant.current_hp = giant.max_health = 10
        giant.base_stats.defense, giant.current_mana = 5, 0
        cast = self.skill(spear, 'drdush')
        with patch.object(board, 'roll_die', return_value=2):
            board.perform_action(cast)
            for cell in ('5,6', '6,5'):
                self.assertIn(cell, board.pending_damage_choice['options'])
                board.perform_action(dict(type='damage_choice', unit_id=spear.unit_id, target_unit_id=cell))
            self.settle(board)
        body = set(board.unit_cells(giant))
        first = {cell for cell in body if Position(5, 6).distance_to(cell) <= 1}
        second = {cell for cell in body if Position(6, 5).distance_to(cell) <= 1}
        self.assertEqual((len(first), len(second), len(first | second)), (2, 2, 3))
        self.outcome(footprint=len(body), each_step=[len(first), len(second)], combined=len(first | second),
                     actual_final_hp=giant.current_hp, attack=spear.stat('attack'), defense=giant.stat('defense'))
        self.assertEqual(giant.current_hp, 9.75)

    def two_steps_hit_both_sides_once_without_chasing_beyond_the_route(self):
        spear, friend, enemy, outside = (create_hero(code, side) for code, side in (
            ('excel_r204', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(spear, 5, 5), (friend, 6, 4), (enemy, 7, 5), (outside, 9, 5)],
                           (spear, enemy, friend, outside), background_side=2)
        for target in (friend, enemy, outside):
            target.current_hp = target.max_health = 10
            target.base_stats.defense, target.current_mana = 3, 0
        declared = self.skill(spear, 'drdush')
        with patch.object(board, 'roll_die', return_value=2):
            board.perform_action(declared)
            for index, cell in enumerate(('6,5', '5,5'), start=1):
                prompt = board.pending_damage_choice
                self.assertIsNotNone(prompt)
                self.assertEqual((prompt['kind'], prompt['action_name']), ('required_placement', f'DRDUSH第{index}/2步'))
                self.assertIn(cell, prompt['options'])
                board.perform_action(dict(type='damage_choice', unit_id=spear.unit_id, target_unit_id=cell))
            self.settle(board)
        self.outcome(route=['6,5', '5,5'], final_position=spear.position.to_dict(), ally_hp=friend.current_hp,
                     enemy_hp=enemy.current_hp, outside_hp=outside.current_hp, log=board.logs[-15:])
        self.assertEqual(spear.position, Position(5, 5))
        self.assertEqual((friend.current_hp, enemy.current_hp, outside.current_hp), (9.5, 9.5, 10))
        with patch.object(board, 'roll_die', return_value=2):
            board.perform_action(declared)
            for cell in ('6,5', '5,5'):
                self.assertIn(cell, board.pending_damage_choice['options'])
                board.perform_action(dict(type='damage_choice', unit_id=spear.unit_id, target_unit_id=cell))
            self.settle(board)
        self.assertEqual((friend.current_hp, enemy.current_hp, outside.current_hp), (9, 9, 10))
        self.assertEqual(spear.get_skill('drdush').uses_this_turn, 2)
        self.outcome(route=['6,5', '5,5'], final_position=spear.position.to_dict(),
                     first_hp=[9.5, 9.5, 10], after_a_separate_cast=[9, 9, 10])
