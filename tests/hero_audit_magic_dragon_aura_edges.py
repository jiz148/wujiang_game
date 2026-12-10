"""R205's live aura as its footprint, native trait, and enemy action type change."""

import random

from hero_audit_magic_dragon_fee_and_aura import MagicDragonFeeAndAura
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class MagicDragonAuraEdges(MagicDragonFeeAndAura):
    def registered_mage_has_the_actual_public_class_and_base_stats(self):
        mage = create_hero('excel_r205', 1)
        self.assertEqual((mage.level, mage.attribute, mage.race, mage.role), (6, '雷', '古龙', '术士'))
        stats = ('attack', 'defense', 'speed', 'attack_range', 'mana')
        self.assertEqual(tuple(mage.stat(name) for name in stats), (3, 3, 3, 4, 5))

    def covered_enemy_can_walk_out_but_cannot_use_an_active_self_leap(self):
        mage, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r205', 2), ('bard', 1)))
        board = self.small_board([(mage, Position(4, 5)), (enemy, Position(8, 5)),
                                  (ally, Position(8, 6))], (mage, enemy, ally))
        cell = Position(5, 5)
        child = self.birth(board, mage, [cell], seed=2)[cell]
        self.advance(board, enemy)
        enemy.current_mana = 1
        enemy.base_stats.attack = 5
        ally.current_mana = 0
        ally.current_hp = ally.max_health = 10
        ally.base_stats.defense = 3
        strike = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        with self.assertRaisesRegex(ActionError, 'DRPLUSH诱敌'):
            board.perform_action(strike)
        self.assertEqual(board.distance_between_units(enemy, child), 3)
        leap = enemy.get_skill('fly_leap')
        self.assertIn(dict(x=11, y=5), leap.preview(board, enemy)['cells'])
        leap_command = self.skill(enemy, leap.code, x=11, y=5)
        refusal = self.try_action(board, leap_command)
        self.outcome(active_leap_refusal=refusal, active_landing=enemy.position.to_dict(),
                     active_paid=1-enemy.current_mana, active_uses=leap.uses_this_turn)
        self.assertIn('DRPLUSH诱敌', refusal or '')
        self.assertEqual((enemy.position, enemy.current_mana, leap.uses_this_turn), (Position(8, 5), 1, 0))
        self.play(board, self.move(enemy, Position(9, 5)))
        self.assertEqual(board.distance_between_units(enemy, child), 4)
        self.play(board, strike)
        self.assertLess(ally.current_hp, 10)
        self.play(board, self.skill(enemy, leap.code, x=9, y=8))
        self.assertEqual((enemy.position, enemy.current_mana, leap.uses_this_turn), (Position(9, 8), 0, 1))
        self.outcome(active_leap_refusal=refusal, normal_walk_exited=True, ally_hp=ally.current_hp,
                     outside_leap_landing=enemy.position.to_dict(), outside_paid=1)

    def self_centered_attack_skill_can_hit_the_only_actual_decoy_recipient(self):
        mage, enemy = create_hero('excel_r205', 1), create_hero('excel_r203', 2)
        board = self.small_board([(mage, Position(4, 6)), (enemy, Position(6, 5))], (mage, enemy))
        cell = Position(5, 5)
        child = self.birth(board, mage, [cell], seed=2)[cell]
        self.advance(board, enemy)
        enemy.current_mana, enemy.base_stats.attack = 0, 5
        child.current_hp = child.max_health = 10
        mage.current_hp = mage.max_health = 10
        smash = enemy.get_skill('drsmash')
        action = self.skill(enemy, smash.code)
        self.assertEqual((smash.target_mode, smash.get_target_units_for_payload(board, enemy, action)),
                         ('self', [child]))
        mage.current_mana = 1
        board.perform_action(dict(type='attack', unit_id=enemy.unit_id, cells=[dict(x=4, y=4)]))
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual((pending.current_unit_id(), pending.queued_action.target_unit_ids),
                         (mage.unit_id, [child.unit_id]))
        self.assertIn('light_wall', {option.action_code for option in pending.options_by_unit[mage.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=mage.unit_id, action_code='light_wall',
                              target_unit_id=child.unit_id))
        self.assertEqual((mage.current_mana, child.current_hp), (0, 10))
        random.seed(2)
        refusal = self.try_action(board, action)
        self.outcome(rejection=refusal, child_hp=child.current_hp, mage_hp=mage.current_hp,
                     smash_used=smash.uses_this_turn)
        self.assertIsNone(refusal)
        self.assertEqual((child.current_hp, mage.current_hp, smash.uses_this_turn), (9, 10, 1))

    def sealing_the_caster_disables_stationary_free_use_until_the_seal_expires(self):
        mage, enemy = create_hero('excel_r205', 1), create_hero('excel_r231', 2)
        board = self.small_board([(mage, Position(5, 5)), (enemy, Position(9, 5))], (mage, enemy))
        mage.current_hp = mage.max_health = 10
        mage.current_mana = enemy.current_mana = 0
        self.play(board, self.move(mage, Position(6, 5)))
        self.birth(board, mage, [Position(5, 4)], seed=2)
        self.advance(board, enemy)
        self.play(board, self.skill(enemy, 'crimson_red_finger', cells=[dict(x=x, y=5) for x in (8, 7, 6)]))
        self.advance(board, mage)
        self.assertTrue(mage.innate_traits_suppressed())
        self.assertFalse(mage.moved_this_turn)
        command = self.skill(mage, 'dragon_plush')
        with self.assertRaisesRegex(ActionError, '魔') as before:
            board.perform_action(command)
        self.assertIsNone(board.pending_damage_choice)
        self.advance(board, mage)
        self.assertFalse(mage.innate_traits_suppressed())
        child = self.birth(board, mage, [Position(7, 6)], seed=2)[Position(7, 6)]
        self.assertEqual((mage.current_mana, child.summoner_id), (0, mage.unit_id))
        stationary = [line for line in board.logs if '免费使用DRPLUSH（stationary）' in line]
        self.assertEqual(len(stationary), 1)
        self.outcome(sealed_stationary_attempt=str(before.exception), after_seal_expiry=stationary)

    def real_native_trait_seal_turns_off_the_living_plush_and_then_it_returns(self):
        mage, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r231', 2), ('bard', 1)))
        board = self.small_board([(mage, Position(6, 7)), (enemy, Position(9, 6)),
                                  (ally, Position(9, 8))], (mage, enemy, ally))
        cell = Position(7, 6)
        child = self.birth(board, mage, [cell], seed=2)[cell]
        child.current_hp = child.max_health = 10
        ally.current_mana = enemy.current_mana = 0
        ally.current_hp = ally.max_health = 10
        ally.base_stats.defense = 3
        enemy.base_stats.attack = 5
        self.advance(board, enemy)
        strike = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id)
        with self.assertRaisesRegex(ActionError, 'DRPLUSH诱敌'):
            board.perform_action(strike)
        region = [dict(x=x, y=6) for x in (8, 7, 6)]
        self.play(board, self.skill(enemy, 'crimson_red_finger', cells=region))
        self.assertTrue(child.alive and child.innate_traits_suppressed())
        self.play(board, strike)
        self.assertLess(ally.current_hp, 10)
        self.advance(board, mage)
        self.assertTrue(child.innate_traits_suppressed())
        self.advance(board, enemy)
        self.assertFalse(child.innate_traits_suppressed())
        with self.assertRaisesRegex(ActionError, 'DRPLUSH诱敌'):
            board.perform_action(strike)
        self.outcome(child_survived=True, protection_expired_and_restored=True, ally_hp=ally.current_hp)

    def previously_applied_field_tick_still_damages_while_its_source_is_taunted(self):
        mage, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r370', 2), ('bard', 1)))
        board = self.small_board([(mage, Position(6, 6)), (enemy, Position(8, 6)),
                                  (ally, Position(8, 7))], (enemy, mage, ally))
        ally.current_hp = ally.max_health = 10
        ally.current_mana = 0
        self.play(board, self.skill(enemy, 'spirit_sun_chain', target_unit_ids=[ally.unit_id]))
        self.assertTrue(ally.has_status('炎阳索束缚'))
        self.advance(board, mage)
        cell = Position(7, 6)
        child = self.birth(board, mage, [cell], seed=2)[cell]
        self.assertEqual(board.distance_between_units(child, enemy), 1)
        permitted, reason = board.attack_target_allowed(enemy, ally)
        self.assertFalse(permitted)
        self.assertIn('DRPLUSH诱敌', reason)
        self.advance(board, ally)
        self.assertEqual(ally.current_hp, 10)
        self.advance(board, enemy)
        self.assertEqual(ally.current_hp, 7.5)
        self.assertTrue(ally.has_status('炎阳索束缚'))
        self.outcome(ordinary_attack_blocked=reason, periodic_real_loss=2.5, actual_hp=ally.current_hp)
