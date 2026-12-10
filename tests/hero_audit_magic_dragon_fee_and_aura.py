"""R205 fee clocks, real zero-attack summon, and DRPLUSH removal."""

import random

from hero_audit_magic_dragon_native_edges import MagicDragonNativeEdges
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.magic_dragon import DragonPlushAura
from wujiang.tactical.heroes.registry import create_hero


class MagicDragonFeeAndAura(MagicDragonNativeEdges):
    def small_board(self, positions, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=12, height=12)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, position in positions:
            board.add_unit(unit, position)
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    def actual_two_free_sources_exact_paid_cost_and_third_own_turn_refresh(self):
        mage, enemy = create_hero('excel_r205', 1), create_hero('excel_r162', 2)
        board = self.small_board([(mage, Position(5, 5)), (enemy, Position(10, 5))], (mage, enemy))
        summon = mage.get_skill('dragon_plush')
        command = self.skill(mage, summon.code)
        mage.current_mana = 0
        first_turn = board.turn_number
        stationary = self.birth(board, mage, [Position(4, 4)], seed=2)[Position(4, 4)]
        self.assertEqual((mage.current_mana, mage.moved_this_turn, summon.uses_this_turn),
                         (0, False, 1))
        periodic = self.birth(board, mage, [Position(4, 5)], seed=2)[Position(4, 5)]
        self.assertEqual((mage.current_mana, mage.moved_this_turn, summon.uses_this_turn),
                         (0, False, 2))
        self.assertTrue(summon.legal_cells(board, mage))
        mage.current_mana = 1
        dice_before = random.getstate()
        with self.assertRaisesRegex(ActionError, '魔'):
            board.perform_action(command)
        self.assertEqual((mage.current_mana, summon.uses_this_turn, len(board.units)), (1, 2, 4))
        self.assertEqual(random.getstate(), dice_before)
        mage.current_mana = 1.5
        paid = self.birth(board, mage, [Position(4, 6)], seed=2)[Position(4, 6)]
        self.assertEqual((mage.current_mana, summon.uses_this_turn, len(board.units)), (0, 3, 5))
        ending_clock = []
        for cell in (Position(6, 5), Position(7, 5)):
            self.advance(board, mage)
            self.play(board, self.move(mage, cell))
            self.assertTrue(mage.moved_this_turn)
            self.assertTrue(summon.legal_cells(board, mage))
            with self.assertRaisesRegex(ActionError, '魔'):
                board.perform_action(command)
            self.assertEqual((mage.current_mana, summon.uses_this_turn, len(board.units)), (0, 0, 5))
            ending_clock.append(board.turn_number)
        self.advance(board, mage)
        self.play(board, self.move(mage, Position(8, 5)))
        self.assertTrue(mage.moved_this_turn)
        again = self.birth(board, mage, [Position(8, 4)], seed=2)[Position(8, 4)]
        self.assertEqual((mage.current_mana, summon.uses_this_turn, len(board.units)), (0, 1, 6))
        free_logs = [line for line in board.logs if '免费使用DRPLUSH' in line]
        self.outcome(initial_turn=first_turn, insufficient_on_own_turns=ending_clock,
                     restored_turn=board.turn_number, paid_before=1.5, paid_after=0,
                     children=[u.unit_id for u in (stationary, periodic, paid, again)],
                     free_sources=free_logs, actual_units=len(board.units))
        self.assertEqual(len(free_logs), 3)
        self.assertIn('stationary', free_logs[0])
        self.assertTrue(all('periodic' in log for log in free_logs[1:]))

    def zero_attack_then_destroyed_aura_releases_mixed_area_attack(self):
        mage, protected, striker, zero_target = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('bard', 1), ('excel_r203', 2), ('elite_soldier', 2)))
        board = self.small_board([(mage, Position(5, 5)), (protected, Position(6, 6)),
                                  (striker, Position(8, 5)), (zero_target, Position(5, 4))],
                                 (mage, striker, protected, zero_target))
        striker.base_stats.attack, striker.current_mana = 5, 0
        protected.current_mana = 0
        protected.current_hp = protected.max_health = 10
        protected.base_stats.defense = 3
        zero_target.current_mana = 0
        zero_target.current_hp = zero_target.max_health = 10
        cell = Position(6, 5)
        child = self.birth(board, mage, [cell], seed=2)[cell]
        aura, = [effect for effect in board.field_effects if isinstance(effect, DragonPlushAura)]
        self.assertEqual(aura.source_unit_id, child.unit_id)
        self.assertTrue(aura.covers(board, striker))
        self.advance(board, mage)
        self.assertEqual(child.stat('attack'), 0)
        self.assertTrue(child.can_take_turn_actions(board))
        self.play(board, dict(type='attack', unit_id=child.unit_id, target_unit_id=zero_target.unit_id))
        self.assertEqual((child.attacks_used, zero_target.current_hp), (1, 10))
        self.advance(board, striker)
        child.current_hp = 0.5
        mixed = dict(type='attack', unit_id=striker.unit_id, cells=[dict(x=6, y=5)])
        clean = dict(type='attack', unit_id=striker.unit_id, cells=[dict(x=6, y=4)])
        self.assertCountEqual(board.effect_units_at_cells(
            board.basic_attack_area_cells_for_payload(striker, mixed), ignore=striker), [child, protected])
        self.assertCountEqual(board.effect_units_at_cells(
            board.basic_attack_area_cells_for_payload(striker, clean), ignore=striker), [child])
        rejection = self.try_action(board, mixed)
        self.assertIn('DRPLUSH诱敌', rejection or '')
        self.assertEqual((striker.attacks_used, child.current_hp, protected.current_hp), (0, 0.5, 10))
        self.play(board, clean)
        self.assertFalse(child.alive)
        self.assertNotIn(child.unit_id, board.units)
        self.assertNotIn(aura, board.field_effects)
        self.assertEqual((striker.attacks_used, protected.current_hp), (1, 10))
        self.play(board, mixed)
        self.outcome(zero_attack_used=child.attacks_used, zero_target_hp=zero_target.current_hp,
                     mixed_rejection_before=rejection, child_destroyed=not child.alive,
                     aura_removed=aura not in board.field_effects,
                     mixed_attack_uses=striker.attacks_used, protected_final_hp=protected.current_hp)
        self.assertEqual((striker.attacks_used, protected.current_hp), (2, 9))

