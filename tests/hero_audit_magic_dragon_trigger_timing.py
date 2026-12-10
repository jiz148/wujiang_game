"""R205 actual stationary birth and Dragon Mark trigger timing."""

import random
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_magic_dragon_fee_and_aura import MagicDragonFeeAndAura
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.magic_dragon import DragonPlush
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MagicDragonTriggerTiming(MagicDragonFeeAndAura):
    def stationary_trait_triggers_actual_birth_on_exactly_thirty_units(self):
        mage, enemy = create_hero('excel_r205', 1), create_hero('excel_r162', 2)
        board = self.fixture([(mage, Position(5, 5)), (enemy, Position(10, 6))],
                             (mage, enemy), reserved=1)
        summon = mage.get_skill('dragon_plush')
        command = self.skill(mage, summon.code)
        mage.current_mana = 0
        self.play(board, self.move(mage, Position(6, 5)))
        self.assertTrue(mage.moved_this_turn)
        before_periodic = {unit.unit_id for unit in board.all_units()}
        self.assertEqual(len(before_periodic), 29)
        self.birth(board, mage, [Position(7, 6)], seed=2)
        before = {unit.unit_id for unit in board.all_units()}
        self.assertEqual(len(before), 30)
        with self.assertRaisesRegex(ActionError, '魔'):
            board.perform_action(command)
        self.assertEqual((mage.current_mana, summon.uses_this_turn), (0, 1))
        self.assertEqual({unit.unit_id for unit in board.all_units()}, before)
        self.advance(board, mage)
        self.assertEqual((mage.moved_this_turn, mage.current_mana), (False, 0))
        self.assertEqual(summon.owner_turns_started - summon.last_periodic_free_turn, 1)
        target = Position(7, 5)
        self.assertIn(target, summon.legal_cells(board, mage))
        walls = {(cell.x, cell.y) for cell in summon.legal_cells(board, mage) if cell != target}
        board.blocked_cells.update(walls)
        placement = self.birth_choice(mage, '7,5')
        random.seed(2)
        wall, cpu = perf_counter(), process_time()
        board.perform_action(command)
        if board.pending_damage_choice is not None:
            board.perform_action(placement)
        self.settle(board)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        board.blocked_cells.difference_update(walls)
        children = [unit for unit in board.all_units() if unit.unit_id not in before]
        self.assertEqual(len(children), 1)
        child = children[0]
        self.assertIsInstance(child, DragonPlush)
        self.assertEqual((child.summoner_id, child.position), (mage.unit_id, target))
        self.assertEqual((mage.moved_this_turn, mage.current_mana, summon.uses_this_turn), (False, 0, 1))
        self.assertEqual(len(board.all_units()), 31)
        free_logs = [line for line in board.logs if '免费使用DRPLUSH' in line]
        self.assertEqual(len(free_logs), 2)
        self.assertIn('periodic', free_logs[0])
        self.assertIn('stationary', free_logs[1])
        self.outcome(before_units=30, after_units=31, moved_control_rejected=True, paid=0,
                     child=child.unit_id, target=target.to_dict(), free_logs=free_logs)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, after_units=31, seed=2, scenario_seed=self.audit_spec['seed'],
            choice=command, required_choice=placement, samples_wall_cpu_ms=[sample],
            verified_components=['StationaryPlushTrait'],
            selection='正式召唤在出招前30单位时用原地资格免费生出一只绒偶，周期资格未恢复',
        ))

    def mark_status_recovers_mana_on_the_actual_next_recipient_turn(self):
        mage, ally, foe = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r203', 1), ('excel_r162', 2)))
        board = self.fixture([(mage, Position(6, 6)), (ally, Position(5, 5)), (foe, Position(10, 8))],
                             (mage, foe, ally))
        units = len(board.all_units())
        self.assertEqual(units, 30)
        ally.current_mana = 0
        before_cap = ally.max_mana()
        mark = self.skill(mage, 'dragon_mark')
        self.play(board, mark)
        self.assertTrue(ally.has_status('龙纹'))
        self.assertEqual((ally.current_mana, ally.max_mana()), (0, before_cap+2))
        end = {'type': 'end_turn'}
        self.play(board, end)
        self.assertIs(board.current_turn_unit(), foe)
        self.assertEqual((ally.current_mana, ally.get_status('龙纹').duration), (0, 4))
        wall, cpu = perf_counter(), process_time()
        self.play(board, end)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertIs(board.current_turn_unit(), ally)
        self.assertEqual((ally.current_mana, ally.max_mana(), ally.get_status('龙纹').duration),
                         (1, before_cap+2, 4))
        log = [line for line in board.logs if f'{ally.name} 因龙纹自然回魔' in line]
        self.assertEqual(len(log), 1)
        self.outcome(untimed_other_turn_mana=0, recipient_after=ally.current_mana,
                     duration=ally.get_status('龙纹').duration, log=log, actual_units=units)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=units, seed=self.audit_spec['seed'], choice=end, mark_choice=mark,
            samples_wall_cpu_ms=[sample], verified_components=['DragonMarkStatus'],
            selection='正式结束前一单位回合，令已获龙纹的受体进入本人轮初，回魔0→1且增益仍剩4',
        ))

    def mark_refresh_preserves_accumulated_mana_but_enemy_magic_immunity_blocks_mark(self):
        first, second, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r205', 1), ('excel_r205', 1), ('excel_r203', 1), ('excel_r204', 2)))
        board = self.small_board([(first, Position(6, 6)), (second, Position(5, 6)),
                                  (ally, Position(6, 5)), (enemy, Position(7, 6))],
                                 (enemy, first, ally, second))
        self.assertTrue(all(unit.race == '古龙' for unit in (first, second, ally, enemy)))
        self.assertFalse(ally.magic_immunity)
        self.assertFalse(enemy.magic_immunity)
        self.play(board, self.skill(enemy, 'spear_dragon_rage'))
        self.assertTrue(ally.magic_immunity)
        self.assertTrue(enemy.magic_immunity)
        self.advance(board, first)
        base = ally.max_mana()
        foe_cap = enemy.max_mana()
        ally.current_mana = base
        spell = self.skill(first, 'dragon_mark')
        self.assertIn(enemy.unit_id, board.build_queued_action(spell).target_unit_ids)
        self.play(board, spell)
        old = ally.get_status('龙纹')
        self.assertIsNotNone(old)
        self.assertEqual((ally.current_mana, ally.max_mana()), (base, base+2))
        self.assertEqual((enemy.has_status('龙纹'), enemy.max_mana()), (False, foe_cap))
        self.advance(board, ally)
        self.assertEqual(ally.current_mana, base+1)
        self.advance(board, second)
        self.assertEqual(old.duration, 3)
        self.assertTrue(ally.magic_immunity)
        self.assertTrue(enemy.magic_immunity)
        self.play(board, self.skill(second, 'dragon_mark'))
        refreshed = ally.get_status('龙纹')
        self.assertIsNotNone(refreshed)
        actual = dict(
            same_race=ally.race == enemy.race == '古龙', current_before_refresh=base+1,
            current_after_refresh=ally.current_mana, cap_after=ally.max_mana(),
            ally_immune=ally.magic_immunity, enemy_immune=enemy.magic_immunity,
            enemy_rejected=not enemy.has_status('龙纹'), new_duration=refreshed.duration,
            number_of_marks=sum(status.name == '龙纹' for status in ally.statuses),
        )
        self.outcome(**actual)
        self.assertIsNot(refreshed, old)
        self.assertEqual(actual, dict(
            same_race=True, current_before_refresh=base+1, current_after_refresh=base+1,
            cap_after=base+2, ally_immune=True, enemy_immune=True, enemy_rejected=True,
            new_duration=4, number_of_marks=1,
        ))

