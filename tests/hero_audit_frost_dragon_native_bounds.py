"""R216 formal clipped front patterns and native self Protection lifecycle."""
from hero_audit_frost_dragon_edges import FrostDragonEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class FrostDragonNativeBounds(FrostDragonEdges):
    def clipped_gale_rectangle_and_thorn_line_accept_complete_in_board_shape_only(self):
        rows = {}
        for code in ('frost_gale', 'ice_thorn'):
            on_line, only_in_rectangle, outside = [create_hero('bard', 2) for _ in range(3)]
            battle, dragon = self.board((on_line, (15, 0)), (only_in_rectangle, (15, 2)), (outside, (11, 2)))
            # Test starting position, away from the inherited 16×14 arena's center.
            dragon.position = Position(12, 0)
            self.assertCountEqual(battle.unit_cells(dragon), [Position(x, y) for y in (0, 1) for x in (12, 13)])
            for unit in (on_line, only_in_rectangle, outside):
                unit.current_mana = 2
            skill = dragon.get_skill(code)
            if code == 'frost_gale':
                legal = [Position(x, y) for y in range(3) for x in (14, 15)]
                invalid = {
                    'partial_clip': legal[:-1],
                    'wrong_shape': [*legal[:-1], Position(14, 3)],
                    'wrong_side_of_body': [Position(x, y) for y in range(3) for x in (10, 11)],
                }
            else:
                legal = [Position(x, 0) for x in (14, 15)]
                invalid = {
                    'too_short': legal[:-1],
                    'bent_between_two_body_rows': [legal[0], Position(15, 1)],
                    'extends_past_board': [*legal, Position(16, 0)],
                    'seventh_cell_at_interior': [Position(x, 0) for x in range(5, 12)],
                }

            def command(cells):
                return self.skill(dragon, code, cells=[cell.to_dict() for cell in cells])

            before = (dragon.current_mana, skill.uses_this_turn, skill.cooldown_remaining)
            offered = skill.preview(battle, dragon)['selection']['patterns']
            self.assertIn(command(legal)['cells'], offered)
            rejected = {}
            for reason, cells in invalid.items():
                with self.assertRaises(ActionError) as caught:
                    battle.perform_action(command(cells))
                rejected[reason] = str(caught.exception)
                self.assertIsNone(battle.pending_chain)
                self.assertEqual((dragon.current_mana, skill.uses_this_turn, skill.cooldown_remaining), before)
            start_sizes = {unit.unit_id: sum(status.name == '冰霜狂风' for status in unit.statuses)
                           for unit in (on_line, only_in_rectangle, outside)}
            queued = battle.build_queued_action(command(legal))
            self.assertCountEqual(queued.target_cells, legal)
            self.play(battle, command(legal))
            counts = [sum(status.name == '冰霜狂风' for status in unit.statuses) - start_sizes[unit.unit_id]
                      for unit in (on_line, only_in_rectangle, outside)]
            values = [unit.current_mana for unit in (on_line, only_in_rectangle, outside)]
            hp = [unit.current_hp for unit in (on_line, only_in_rectangle, outside)]
            rows[code] = dict(body=[cell.to_dict() for cell in battle.unit_cells(dragon)],
                              valid=command(legal)['cells'], rejected=rejected, frozen_targets=queued.target_unit_ids,
                              received_new_debuffs=counts, remaining_mana=values, hp=hp,
                              cooldown=skill.cooldown_remaining, uses=skill.uses_this_turn)
            self.evidence(tests=rows)
            if code == 'frost_gale':
                self.assertCountEqual(queued.target_unit_ids, [on_line.unit_id, only_in_rectangle.unit_id])
                self.assertEqual((counts, values, hp), ([1, 1, 0], [2, 2, 2], [8, 8, 8]))
            else:
                self.assertEqual(queued.target_unit_ids, [on_line.unit_id])
                self.assertEqual((values, counts, skill.cooldown_remaining), ([0, 2, 2], [0, 0, 0], 3))

    def protection_is_self_only_exhausts_two_layers_then_expires_and_refreshes(self):
        first, second, ally = (create_hero('bard', side) for side in (2, 2, 1))
        battle, dragon = self.board((first, (8, 4)), (second, (4, 8)), (ally, (7, 5)), total=30)
        self.assertEqual(len(battle.unit_cells(dragon)), 4)
        first.base_attack_actions_per_turn = 4
        first.base_stats.attack = second.base_stats.attack = 8
        dragon.current_mana = 3
        self.assertFalse(battle.has_weather('寒霜'))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), first)

        def strike(unit, victim, selected_cell):
            return dict(type='attack', unit_id=unit.unit_id, target_unit_id=victim.unit_id,
                        **selected_cell.to_dict())

        def protection_window(attack):
            battle.perform_action(attack)
            window = battle.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual((window.current_unit_id(), window.queued_action.speed, window.queued_action.target_unit_ids),
                             (dragon.unit_id, 1, [dragon.unit_id]))
            self.assertIn(('protection', 2), {(choice.action_code, choice.chain_speed)
                                             for choice in window.options_by_unit[dragon.unit_id]})
            return window

        ally_attack = strike(first, ally, ally.position)
        battle.perform_action(ally_attack)
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((ally.current_hp, dragon.current_hp, dragon.current_mana), (7, 8, 3))
        incoming = strike(first, dragon, Position(5, 4))
        window = protection_window(incoming)
        answer = dict(type='chain_react', unit_id=dragon.unit_id, action_code='protection',
                      target_unit_ids=[dragon.unit_id])
        false_answer = {**answer, 'target_unit_ids': [ally.unit_id]}
        with self.assertRaises(ActionError):
            battle.perform_action(false_answer)
        self.assertIs(battle.pending_chain, window)
        self.assertEqual((dragon.current_mana, dragon.total_shields()), (3, 0))

        receipts = []

        def snapshot(tag):
            receipts.append(dict(phase=tag, hp=dragon.current_hp, mana=dragon.current_mana,
                                 shields=dragon.total_shields(), working_unit=battle.current_turn_unit().unit_id))
            return dragon.current_hp, dragon.current_mana, dragon.total_shields()

        self.play(battle, answer)
        self.assertEqual(snapshot('paid_self_reaction'), (8, 2, 1))
        self.play(battle, incoming)
        self.assertEqual(snapshot('second_hit_consumes_leftover'), (8, 2, 0))
        self.assertTrue(dragon.can_pay_mana(1))
        queued = battle.build_queued_action(incoming)
        self.assertNotIn('protection', {option.action_code for option in battle.available_reaction_options(dragon, queued)})
        self.play(battle, incoming)
        self.assertEqual(snapshot('third_same_turn_unprotected'), (7, 2, 0))
        self.assertEqual(first.attacks_used, 4)
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), second)
        protection_window(strike(second, dragon, Position(4, 5)))
        self.play(battle, answer)
        self.assertEqual(snapshot('new_enemy_turn_legal'), (7, 1, 1))
        self.play(battle, {'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), ally)
        self.assertEqual(snapshot('new_shield_expires'), (7, 1, 0))
        self.evidence(receipts=receipts, ally_took_real_unprotected_damage=True, charged_wrong_target=False,
                      active_board_units=len(battle.all_units()), full_body=True)
