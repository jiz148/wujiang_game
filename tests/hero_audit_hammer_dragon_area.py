"""R203's own repeated area attack and shared range-damage boundaries."""

from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class HammerDragonArea(BigStoneChoices):
    def board(self, pieces, order, *, reserved=0, background_side=1):
        board = super().board(pieces, order, reserved=reserved, background_side=background_side)
        board.fast_ai_simulation = False
        return board

    def second_actual_smash_segment_hits_the_enemy_replacement_inside_the_original_ring(self):
        hammer, target, guardian, friend = (create_hero(code, side) for code, side in (
            ('excel_r203', 1), ('bard', 2), ('excel_r281', 2), ('bard', 1)))
        board = self.board([(hammer, 4, 4), (target, 5, 4), (guardian, 6, 4), (friend, 4, 5)],
                           (hammer, target, guardian, friend), background_side=2)
        for unit in (target, guardian, friend):
            unit.current_hp = unit.max_health = 10
            unit.base_stats.defense = 3
        target.current_mana, guardian.current_mana, friend.current_mana = 0, 1, 0
        cast = self.skill(hammer, 'drsmash')
        with patch.object(board, 'roll_die', return_value=3):
            board.perform_action(cast)
            for _ in range(12):
                window = board.pending_chain
                self.assertIsNotNone(window)
                if window.queued_action.payload.get('segment_index') == 2 and window.current_unit_id() == guardian.unit_id:
                    break
                board.perform_action(dict(type='chain_skip'))
            else:
                self.fail('第二段未找到防御水银连锁')
            self.assertEqual((target.current_hp, guardian.current_hp, friend.current_hp), (9, 10, 10))
            self.assertIn('mercury_defense', {option.action_code for option in window.options_by_unit[guardian.unit_id]})
            board.perform_action(dict(type='chain_react', unit_id=guardian.unit_id, action_code='mercury_defense'))
            for kind, answer in (('required_unit_selection', target.unit_id), ('required_placement', '6,3')):
                for _ in range(12):
                    if board.pending_damage_choice is not None or board.pending_chain is None:
                        break
                    board.perform_action(dict(type='chain_skip'))
                choice = board.pending_damage_choice
                self.assertIsNotNone(choice)
                self.assertEqual((choice['kind'], choice['unit_id']), (kind, guardian.unit_id))
                self.assertIn(answer, choice['options'])
                board.perform_action(dict(type='damage_choice', unit_id=guardian.unit_id, target_unit_id=answer))
            self.settle(board)
        self.outcome(original_hp=target.current_hp, replacement_hp=guardian.current_hp, allied_hp=friend.current_hp,
                     original_position=target.position.to_dict(), replacement_position=guardian.position.to_dict())
        self.assertEqual((target.position, guardian.position), (Position(6, 3), Position(5, 4)))
        self.assertEqual((target.current_hp, guardian.current_hp, friend.current_hp), (9, 8, 10))

    def two_attacks_hit_current_allied_and_multicell_recipients(self):
        hammer, ally, giant = (create_hero(code, side) for code, side in (
            ('excel_r203', 1), ('bard', 1), ('excel_r197', 2)))
        giant.traits.clear()
        board = self.board([(hammer, 3, 4), (ally, 4, 4), (giant, 5, 4)],
                           (hammer, giant, ally), background_side=2)
        for target in (ally, giant):
            target.current_hp = target.max_health = 10
            target.current_mana = 0
        ally.base_stats.defense, giant.base_stats.defense = 3, 4
        area = [Position(x, y) for y in (4, 5) for x in (4, 5)]
        strike = dict(type='attack', unit_id=hammer.unit_id, cells=[dict(x=4, y=4)])
        self.assertEqual(board.unit_hit_count_for_cells(giant, area), 2)
        self.assertEqual(hammer.attack_actions_per_turn(), 2)
        declared = board.build_queued_action(strike).target_unit_ids
        units = len(board.all_units())
        self.assertEqual(units, 30)
        wall, cpu = perf_counter(), process_time()
        self.play(board, strike)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        first = (ally.current_hp, giant.current_hp)
        self.play(board, strike)
        second = (ally.current_hp, giant.current_hp)
        self.outcome(first=first, second=second, declared=declared, actual_damage_contexts=board.logs[-18:])
        self.assertCountEqual(declared, [ally.unit_id, giant.unit_id])
        self.assertEqual((first, second, hammer.attacks_used), ((9, 9), (8, 8), 2))
        with self.assertRaises(ActionError):
            board.perform_action(strike)
        self.assertEqual((ally.current_hp, giant.current_hp, hammer.attacks_used), (8, 8, 2))
        self.advance(board, hammer)
        self.assertEqual(hammer.attacks_used, 0)
        self.play(board, strike)
        self.assertEqual(giant.current_hp, 7)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=units,
                    seed=self.audit_spec['seed'], choice=strike, samples_wall_cpu_ms=[sample],
                    verified_components=['HammerAreaAttack'], selection='正式2×2普攻命中双方实际受体'))
