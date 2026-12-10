"""R212 real temporary flight through release, recovery cap and native ion scope."""

from hero_audit_honda_release_rules import HondaReleaseRules
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.registry import create_hero


class HondaFlightAndShield(HondaReleaseRules):
    def real_sky_bond_survives_release_until_owner_turn_end_and_recovery_caps_health(self):
        honda, eagle, enemy = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('excel_r065', 1), ('bard', 2)))
        board = self.arena([(honda, (5, 5)), (eagle, (2, 5)), (enemy, (14, 10))],
                           (eagle, enemy, honda))
        honda.current_hp, honda.max_health, honda.current_mana = 3.9, 4, 0
        enemy.current_mana = 0
        self.assertTrue(any(isinstance(trait, FlyingTrait) for trait in honda.traits))
        self.play(board, self.skill(eagle, 'eagle_sky_bond', target_unit_id=honda.unit_id))
        self.assertEqual((honda.position, honda.has_flying, len(board.unit_cells(honda))),
                         (Position(3, 5), True, 4))
        flight = honda.get_status('天空纽带飞行')
        self.assertEqual(flight.duration, 1)
        self.assertEqual(eagle.get_skill('eagle_sky_bond').uses_this_battle, 1)
        self.advance(board, enemy)
        self.assertIs(honda.get_status('天空纽带飞行'), flight)
        self.advance(board, honda)
        self.assertEqual((flight.duration, honda.current_hp, honda.current_mana), (1, 3.9, 0))
        start, far = Position(4, 5), Position(8, 5)
        board.special_terrain_cells.update((6, y) for y in range(board.height))
        self.release(board, honda, start)
        self.assertEqual((honda.position, honda.has_flying, honda.ignore_units_while_moving,
                          honda.current_hp, honda.current_mana), (start, True, True, 3.9, 5))
        self.assertFalse(any(isinstance(trait, FlyingTrait) for trait in honda.traits))
        self.assertIs(honda.get_status('天空纽带飞行'), flight)
        self.play(board, self.movement(honda, far))
        self.assertEqual((honda.position, honda.normal_move_actions_used), (far, 1))
        self.play(board, {'type': 'end_turn'})
        self.assertFalse(honda.has_flying)
        self.assertFalse(honda.ignore_units_while_moving)
        self.assertFalse(honda.has_status('天空纽带飞行'))
        self.assertTrue(honda.has_status('限制解除'))
        self.assertEqual(honda.current_hp, 3.9)
        self.advance(board, honda)
        self.assertEqual((honda.current_hp, honda.current_mana, honda.max_health, honda.max_mana()),
                         (4, 5, 4, 5))
        with self.assertRaises(ActionError):
            board.perform_action(self.movement(honda, start))
        self.assertEqual((board.unit_cells(honda), honda.has_flying), ([far], False))
        self.evidence(actual_bond_pulled_original_body=True, native_trait_removed_but_temporary_flight_kept=True,
                      crossed_terrain_then_grounded_reverse_walk_rejected=True,
                      flight_expired_only_at_own_end=True, actual_next_turn_healed_3_9_to_4=True,
                      current_mana_remained_capped=5)

    def native_ion_unused_layer_expires_in_same_chain_and_uses_refresh_on_other_enemy_turn(self):
        honda, evader, dragon, archer = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('excel_r168', 1), ('excel_r052', 2), ('bard', 2)))
        board = self.arena([(honda, (5, 3)), (evader, (5, 5)), (dragon, (8, 5)), (archer, (4, 8))],
                           (dragon, archer, honda, evader))
        honda.current_mana, evader.current_mana, archer.current_mana = 0, 0.5, 0
        archer.base_stats.attack = 8
        evader.current_hp = evader.max_health = 8
        gale = dragon.get_skill('black_flame_gale')
        cells = next(cells for cells in gale.patterns(board, dragon) if evader.position in cells)
        blast = self.skill(dragon, gale.code, cells=[cell.to_dict() for cell in cells])
        self.assertCountEqual(board.build_queued_action(blast).target_unit_ids, [evader.unit_id])
        board.perform_action(blast)
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        board.perform_action(dict(type='chain_react', unit_id=evader.unit_id,
                                  action_code='evasion', x=4, y=5))
        self.assertEqual(board.pending_chain.current_unit_id(), honda.unit_id)
        hand = dict(type='chain_react', unit_id=honda.unit_id, action_code='ion_shield',
                    target_unit_ids=[evader.unit_id])
        initial_log = len(board.logs)
        self.play(board, hand)
        self.assertEqual((evader.position, evader.current_hp, evader.total_shields()), (Position(4, 5), 8, 0))
        self.assertTrue(any('获得了 1 层临时护盾' in line for line in board.logs[initial_log:]))
        self.assertFalse(any('护盾挡下了伤害' in line for line in board.logs[initial_log:]))
        first_enemy_turn = board.turn_number
        self.assertEqual((honda.current_mana, honda.get_skill('ion_shield').uses_this_turn), (0, 1))
        self.advance(board, archer)
        board.perform_action(self.strike(archer, evader))
        self.assertEqual(board.pending_chain.current_unit_id(), honda.unit_id)
        self.assertIn('ion_shield', {item.action_code for item in board.pending_chain.options_by_unit[honda.unit_id]})
        self.play(board, hand)
        self.assertEqual((evader.current_hp, evader.total_shields(), honda.get_skill('ion_shield').uses_this_turn),
                         (8, 0, 1))
        self.assertGreater(board.turn_number, first_enemy_turn)
        self.evidence(temporary_layer_actually_applied_then_unused_and_expired=True,
                      later_enemy_action_actually_blocked=True, same_enemy_turn_counter=1,
                      other_enemy_turn_counter=1, fee_in_both=0, actual_evasion=evader.position.to_dict())
