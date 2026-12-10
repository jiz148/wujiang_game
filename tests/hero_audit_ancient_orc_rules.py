"""R201's native fire recipients and actual growth resets."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_big_stone_ai import BigStoneChoices, Position
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.ancient_orc import AncientOrcRoarField
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AncientOrcRules(BigStoneChoices):
    def board(self, pieces, order, *, reserved=0, background_side=1):
        board = super().board(pieces, order, reserved=reserved, background_side=background_side)
        board.fast_ai_simulation = False
        return board

    def attack_is_recomputed_after_the_next_segment_opens(self):
        orc, witness, guardian = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('excel_r281', 2)))
        board = self.board([(orc, 4, 4), (witness, 6, 4), (guardian, 7, 4)],
                           (orc, witness, guardian), background_side=2)
        witness.current_hp, witness.max_health, witness.current_mana = 10, 10, 0
        witness.base_stats.defense, guardian.current_mana = 4, 1
        cells = [dict(x=x, y=y) for y in (4, 5) for x in (5, 6)]
        self.assertEqual(orc.stat('attack'), 4)
        board.perform_action(self.skill(orc, 'ancient_orc_fenghuo', cells=cells))
        for _ in range(12):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if window.queued_action.payload.get('segment_index') == 2:
                break
            board.perform_action({'type': 'chain_skip'})
        else:
            self.fail('第二段未打开真实连锁窗口')
        self.assertEqual(witness.current_hp, 9.5)
        # Change one input while the second segment awaits resolution.
        orc.add_status(StatModifierStatus('实测攻势', attack_delta=1), source=orc)
        self.assertEqual(orc.stat('attack'), 5)
        self.settle(board)
        self.outcome(segment=2, attack_before=4, attack_after=5, hp_after_first=9.5, final_hp=witness.current_hp)
        self.assertEqual(witness.current_hp, 7.5)

    def fire_counts_the_covered_body_cells_on_each_independent_hit(self):
        orc, bulky = create_hero('excel_r201', 1), create_hero('excel_r197', 2)
        board = self.board([(orc, 4, 4), (bulky, 5, 4)], (orc, bulky), background_side=2)
        bulky.current_hp, bulky.max_health, bulky.current_mana = 10, 10, 0
        bulky.base_stats.defense = 6
        cells = [Position(x, y) for y in (4, 5) for x in (5, 6)]
        self.assertEqual(board.unit_hit_count_for_cells(bulky, cells), 4)
        action = self.skill(orc, 'ancient_orc_fenghuo', cells=[cell.to_dict() for cell in cells])
        self.assertEqual(board.build_queued_action(action).target_unit_ids, [bulky.unit_id])
        self.assertLess(orc.stat('attack'), bulky.stat('defense'))
        self.play(board, action)
        self.assertEqual(bulky.current_hp, 7)

    def a_real_second_segment_swap_hurts_the_new_occupant(self):
        orc, original, guardian = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('excel_r281', 2)))
        board = self.board([(orc, 4, 4), (original, 6, 4), (guardian, 7, 4)],
                           (orc, original, guardian), background_side=2)
        old_cell, escape = original.position, Position(6, 3)
        for enemy in (original, guardian):
            enemy.current_hp, enemy.max_health, enemy.base_stats.defense = 10, 10, 3
        original.current_mana, guardian.current_mana = 0, 1
        area = [Position(x, y).to_dict() for y in (4, 5) for x in (5, 6)]
        action = self.skill(orc, 'ancient_orc_fenghuo', cells=area)
        board.perform_action(action)
        for _ in range(12):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if (window.queued_action.payload.get('segment_index') == 2
                    and window.current_unit_id() == guardian.unit_id):
                break
            board.perform_action({'type': 'chain_skip'})
        else:
            self.fail('第二段未打开防御水银的真实连锁窗口')
        self.assertEqual((original.current_hp, guardian.current_hp), (9, 10))
        self.assertIn('mercury_defense', {option.action_code for option in window.options_by_unit[guardian.unit_id]})
        reaction = dict(type='chain_react', unit_id=guardian.unit_id, action_code='mercury_defense')
        board.perform_action(reaction)
        for kind, value in (('required_unit_selection', original.unit_id), ('required_placement', '6,3')):
            for _ in range(12):
                if board.pending_damage_choice is not None or board.pending_chain is None:
                    break
                board.perform_action({'type': 'chain_skip'})
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id']), (kind, guardian.unit_id))
            self.assertIn(value, prompt['options'])
            board.perform_action(dict(type='damage_choice', unit_id=guardian.unit_id, target_unit_id=value))
        self.settle(board)
        self.outcome(area=area, reaction=reaction, original_cell=old_cell.to_dict(),
                     original_hp=original.current_hp, replacement_hp=guardian.current_hp)
        self.assertEqual((original.position, guardian.position), (escape, old_cell))
        self.assertEqual((original.current_hp, guardian.current_hp), (9, 8))

    def an_unrestricted_fire_area_hits_both_sides_in_each_segment(self):
        orc, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('elite_soldier', 2), ('bard', 1)))
        board = self.board([(orc, 4, 4), (enemy, 6, 4), (ally, 6, 5)],
                           (orc, enemy, ally), background_side=2)
        for target in (enemy, ally):
            target.current_mana, target.base_stats.defense = 0, 3
            target.current_hp = target.max_health = 10
        selected = [Position(x, y).to_dict() for y in (4, 5) for x in (5, 6)]
        fire = orc.get_skill('ancient_orc_fenghuo')
        action = self.skill(orc, fire.code, cells=selected)
        declaration = board.build_queued_action(action)
        self.play(board, action)
        self.outcome(action=action, declared_targets=declaration.target_unit_ids,
                     friend=ally.current_hp, foe=enemy.current_hp, cooldown=fire.cooldown_remaining)
        self.assertCountEqual(declaration.target_unit_ids, [enemy.unit_id, ally.unit_id])
        self.assertEqual((enemy.current_hp, ally.current_hp, fire.cooldown_remaining), (7, 7, 2))
        with self.assertRaises(ActionError):
            board.perform_action(action)
        self.advance(board, orc)
        self.assertEqual(fire.cooldown_remaining, 1)
        with self.assertRaises(ActionError):
            board.perform_action(action)
        self.advance(board, orc)
        self.assertEqual(fire.cooldown_remaining, 0)
        self.play(board, action)
        self.assertEqual(fire.cooldown_remaining, 2)

    def only_the_orcs_actual_hero_defeat_during_roar_resets_growth(self):
        orc, outside, knight, ally, near_ally, reserve = (create_hero(code, side) for code, side in (
            ('excel_r201', 1), ('bard', 2), ('excel_r200', 2), ('bard', 1), ('bard', 2), ('bard', 2)))
        soldier = create_hero('strategy_mountain_soldier', 2)
        # Three earlier defeats bring the timed native reset to exactly 30 units.
        board = self.board([(orc, 4, 4), (outside, 5, 4), (knight, 4, 5),
                            (ally, 9, 9), (near_ally, 10, 9), (reserve, 3, 4)],
                           (orc, ally, knight, reserve), reserved=-2, background_side=2)
        mount = board.mounted_unit_for(knight)
        self.assertIsNotNone(mount)
        names = ('attack', 'defense', 'speed')
        initial = tuple(orc.stat(stat) for stat in names)
        growth = orc.get_skill('ancient_orc_growth')
        cast = self.skill(orc, growth.code)
        self.play(board, cast)
        self.assertEqual(tuple(orc.stat(stat) for stat in names), tuple(value + 1 for value in initial))
        with self.assertRaises(ActionError):
            board.perform_action(cast)

        outside.current_hp, outside.current_mana = .25, 0
        self.play(board, self.attack(orc, outside))
        self.assertNotIn(outside.unit_id, board.units)
        self.assertEqual(growth.uses_this_battle, 1)
        roar = self.skill(orc, 'ancient_orc_roar')
        self.play(board, roar)
        field = next(effect for effect in board.field_effects if isinstance(effect, AncientOrcRoarField))
        self.advance(board, ally)
        ally.base_stats.attack, near_ally.current_hp, near_ally.current_mana = 8, .25, 0
        self.play(board, self.attack(ally, near_ally))
        self.assertNotIn(near_ally.unit_id, board.units)
        self.assertEqual(growth.uses_this_battle, 1)
        self.advance(board, orc)
        mount.current_hp, knight.current_mana = .25, 0
        self.play(board, self.attack(orc, mount))
        self.assertNotIn(mount.unit_id, board.units)
        self.assertIn(knight.unit_id, board.units)
        self.assertEqual(growth.uses_this_battle, 1)
        board.add_unit(soldier, Position(8, 4))
        self.assertFalse(field.inside(board, soldier))
        soldier.current_hp, soldier.base_stats.defense = .25, 1
        orc.base_attack_actions_per_turn = 2
        orc.base_stats.attack_range = 4
        troop_hit = self.attack(orc, soldier)
        self.assertTrue(board.attack_target_allowed(orc, soldier)[0])
        self.play(board, troop_hit)
        self.outcome(soldier=soldier.unit_id, hp=soldier.current_hp, logs=board.logs[-18:],
                     growth_uses_after_army_defeat=growth.uses_this_battle)
        self.assertNotIn(soldier.unit_id, board.units)
        self.assertEqual(growth.uses_this_battle, 1)
        orc.base_stats.attack_range = 1

        self.advance(board, orc)
        self.assertIn(field, board.field_effects)
        knight.current_hp, knight.current_mana = .25, 0
        actual_units = len(board.all_units())
        self.assertEqual(actual_units, 30)
        final_hit = self.attack(orc, knight)
        wall, cpu = perf_counter(), process_time()
        self.play(board, final_hit)
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.assertNotIn(knight.unit_id, board.units)
        self.assertEqual(growth.uses_this_battle, 0)
        self.play(board, cast)
        self.assertEqual(tuple(orc.stat(stat) for stat in names), tuple(value + 2 for value in initial))
        self.advance(board, orc)
        self.assertNotIn(field, board.field_effects)
        reserve.current_hp, reserve.current_mana = .25, 0
        self.play(board, self.attack(orc, reserve))
        self.assertNotIn(reserve.unit_id, board.units)
        self.assertEqual(growth.uses_this_battle, 1)
        self.assertEqual(tuple(orc.stat(stat) for stat in names), tuple(value + 2 for value in initial))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units,
                    seed=self.audit_spec['seed'], choice=final_hit, samples_wall_cpu_ms=[sample],
                    verified_components=['AncientOrcRoarField'],
                    selection='怒吼仍活跃时本体实际击破敌将，重置膨胀'))
