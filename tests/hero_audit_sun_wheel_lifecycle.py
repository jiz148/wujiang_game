"""R211 native zero-cost summon, turn readiness, death cleanup and footprint damage."""

from hero_audit_sun_wheel_defenses import SunWheelDefenses
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.golden_wheel_lucun import WheelBurnArea, WheelSunlight
from wujiang.tactical.heroes.registry import create_hero


class SunWheelLifecycle(SunWheelDefenses):
    def wheel_summons_free_waits_its_own_slot_cannot_walk_or_attack_and_dies_with_lucun(self):
        owner, killer, reserve, witness = (create_hero(code, side) for code, side in (
            ('excel_r211', 1), ('bard', 2), ('bard', 1), ('bard', 2)))
        board = self.arena([(owner, (5, 5)), (killer, (4, 5)), (reserve, (15, 15)),
                            (witness, (11, 5))], (owner, killer, reserve, witness))
        owner.current_hp, owner.current_mana = 0.25, 0
        killer.current_mana, killer.base_stats.attack = 0, 3
        witness.current_hp = witness.max_health = 8
        witness.base_stats.defense, witness.current_mana = 5, 0
        anchor, open_landing = Position(6, 4), Position(6, 7)
        summon = owner.get_skill('sun_wheel_summon')
        self.assertEqual(summon.mana_cost, 0)
        self.assertIn(anchor.to_dict(), summon.preview(board, owner)['cells'])
        wheel = self.summon(board, owner, anchor)
        self.assertEqual((owner.current_mana, summon.uses_this_battle, wheel.current_mana), (0, 1, 0))
        self.assertEqual(len(board.unit_cells(wheel)), 9)
        self.assertFalse(wheel.can_take_turn_actions(board))
        self.assertIn(wheel, board.current_turn_bundle_units())
        self.assertFalse(wheel.turn_ready)
        cells = [Position(x, y) for x in range(10, 14) for y in range(4, 8)]
        blast = self.skill(wheel, 'sun_wheel_blast', cells=[cell.to_dict() for cell in cells])
        with self.assertRaises(ActionError):
            board.perform_action(blast)
        self.assertFalse(any(isinstance(field, WheelBurnArea) for field in board.field_effects))
        self.advance(board, killer)
        self.assertFalse(wheel.can_take_turn_actions(board))
        self.advance(board, owner)
        self.assertTrue(wheel.can_take_turn_actions(board))
        self.assertIn(wheel, board.current_turn_bundle_units())
        self.assertTrue(board.can_place_unit(wheel, open_landing, ignore=wheel, mover=wheel))
        self.assertTrue(wheel.cannot_move)
        self.assertTrue(wheel.cannot_attack)
        self.assertEqual((wheel.stat('speed'), wheel.stat('attack')), (0, 0))
        with self.assertRaises(ActionError):
            board.perform_action(dict(type='move', unit_id=wheel.unit_id, **open_landing.to_dict()))
        with self.assertRaises(ActionError):
            board.perform_action(self.strike(wheel, killer))
        self.assertEqual((wheel.position, wheel.normal_move_actions_used, wheel.attacks_used), (anchor, 0, 0))
        self.play(board, blast)
        burn, = [effect for effect in board.field_effects if isinstance(effect, WheelBurnArea)]
        weather, = [effect for effect in board.field_effects if isinstance(effect, WheelSunlight)]
        self.assertEqual((witness.current_hp, wheel.current_mana, wheel.get_skill('sun_wheel_blast').uses_this_turn),
                         (7.5, 0, 1))
        self.assertEqual((burn.source_unit_id, weather.source_unit_id), (wheel.unit_id, wheel.unit_id))
        owner.current_mana = 0
        self.advance(board, killer)
        board.perform_action(self.strike(killer, owner))
        prompt = self.reach_prompt(board, owner, 'wheel_transfer')
        self.assertEqual((prompt['options'], prompt['choice_context']['damage']), ([wheel.unit_id], 1))
        self.choose_unit(board, owner, 'decline')
        self.settle(board)
        self.assertNotIn(owner.unit_id, board.units)
        self.assertNotIn(wheel.unit_id, board.units)
        self.assertIn(owner, board.destroyed_units)
        self.assertIn(wheel, board.destroyed_units)
        self.assertTrue(reserve.alive)
        self.assertIsNone(board.winner)
        self.assertNotIn(weather, board.field_effects)
        self.assertNotIn(burn, board.field_effects)
        self.assertFalse(board.unit_in_weather('烈日', witness))
        self.play(board, {'type': 'end_turn'})
        self.assertEqual(witness.current_hp, 7.5)
        self.evidence(zero_mana_owner_summons_real_wheel=True, same_entry_and_enemy_turn_inactive=True,
                      next_true_owner_slot_casts=True, move_and_basic_rejected_without_cost=True,
                      live_optional_transfer_declined=True, owner_killed_by_actual_attack=True,
                      dependent_wheel_died_and_locals_removed=True, no_remainder_end_turn_damage=True,
                      match_continued_with_reserve=True)

    def same_actual_two_by_two_body_takes_coverage_bonus_in_blast_and_in_later_burn(self):
        observations = []
        for covered, wanted in ((1, 0.125), (4, 1)):
            owner, target = create_hero('excel_r211', 1), create_hero('excel_r232', 2)
            target_anchor = (13, 7) if covered == 1 else (10, 5)
            board = self.arena([(owner, (5, 5)), (target, target_anchor)], (owner, target))
            wheel = self.summon(board, owner, Position(6, 4))
            target.current_hp = target.max_health = 10
            target.base_stats.defense, target.current_mana = 7, 0
            self.advance(board, owner)
            self.assertEqual(len(board.unit_cells(target)), 4)
            selected = [Position(x, y) for x in range(10, 14) for y in range(4, 8)]
            self.assertEqual(board.unit_hit_count_for_cells(target, selected), covered)
            command = self.skill(wheel, 'sun_wheel_blast', cells=[cell.to_dict() for cell in selected])
            self.assertEqual(board.build_queued_action(command).target_unit_ids, [target.unit_id])
            self.play(board, command)
            after_blast = target.current_hp
            self.assertEqual(after_blast, 10 - wanted)
            self.advance(board, target)
            self.assertEqual(target.current_hp, after_blast)
            self.play(board, {'type': 'end_turn'})
            self.assertEqual(target.current_hp, 10 - 2 * wanted)
            observations.append(dict(covered_body_cells=covered, after_blast=after_blast,
                                     after_enemy_turn_end=target.current_hp,
                                     one_declared_body=True, each_hit_actual_hp_loss=wanted))
        self.evidence(branches=observations)

