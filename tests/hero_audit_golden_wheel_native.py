"""R211 real wheel placement, blast declaration and later burn windows."""

from pathlib import Path
import json
import random

from hero_audit_mirror_common import MirrorCommonAudit
from hero_audit_trident_input_edges import TridentInputEdges
from wujiang.tactical.engine.core import ActionError, Battle, Position, Trait
from wujiang.tactical.heroes.golden_wheel_lucun import SunWheel, WheelBurnArea
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai_acceleration import _id_state
from wujiang.tools.ai_stress import atomic_json


class WheelEntrant(Trait):
    def __init__(self, evader, entrant, key, code):
        super().__init__('日轮区域进出见证')
        self.evader, self.entrant = evader, entrant
        self.key, self.code = key, code
        self.old_cell = evader.position

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        codes = (declared.payload.get(self.key), declared.payload.get('origin_skill_code'))
        if (self.code in codes and reaction.actor_id == self.evader.unit_id
                and reaction.payload.get('action_code') == 'evasion'):
            battle.move_unit(self.entrant, self.old_cell, via_skill=True, forced=True,
                             triggered_by_reaction=True, max_distance=1)


class GoldenWheelNative(MirrorCommonAudit):
    def arena(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=20, height=20)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.settle(board)
        self.assertIs(board.current_turn_unit(), order[0])
        return board

    @staticmethod
    def evidence(**data):
        atomic_json(Path('outcome.json'), data)

    def summon(self, board, owner, x=4, y=3):
        self.play(board, self.skill(owner, 'sun_wheel_summon', x=x, y=y))
        return next(unit for unit in board.all_units() if isinstance(unit, SunWheel))

    def strike_board(self):
        owner, evader = [create_hero(code, side) for code, side in (('excel_r211', 1), ('excel_r164', 2))]
        entrant, witness, other = [create_hero('bard', 2) for _ in range(3)]
        ally = create_hero('bard', 1)
        board = self.arena([(owner, 3, 3), (evader, 10, 5), (entrant, 11, 6), (witness, 8, 4),
                            (other, 15, 8), (ally, 9, 6)], (owner, other, evader, entrant, witness, ally))
        for unit in (evader, entrant, witness, ally):
            unit.current_hp = unit.max_health = 10
            unit.base_stats.defense, unit.current_mana = 5, 0
        wheel = self.summon(board, owner)
        self.assertFalse(wheel.can_take_turn_actions(board))
        self.advance(board, other)
        self.advance(board, owner)
        self.assertTrue(wheel.can_take_turn_actions(board))
        cells = [dict(x=x, y=y) for x in range(7, 11) for y in range(4, 8)]
        declaration = self.skill(wheel, 'sun_wheel_blast', cells=cells)
        return board, owner, wheel, evader, entrant, witness, other, ally, declaration

    def evade_east(self, board, evader):
        for _ in range(len(board.all_units()) + 1):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if window.current_unit_id() == evader.unit_id:
                self.assertIn('evasion', {option.action_code for option in window.options_by_unit[evader.unit_id]})
                board.perform_action(dict(type='chain_react', unit_id=evader.unit_id,
                                          action_code='evasion', x=11, y=5))
                self.settle(board)
                return
            board.perform_action({'type': 'chain_skip'})
        self.fail('未得到真实回避窗口')

    def formal_blast_preserves_original_receivers_after_chain_evasion(self):
        board, _, wheel, evader, entrant, witness, _, ally, attack = self.strike_board()
        evader.current_mana = 0.5
        wheel.traits.append(WheelEntrant(evader, entrant, 'skill_code', 'sun_wheel_blast').bind(wheel))
        self.assertIn(wheel, board.current_turn_bundle_units())
        board.perform_action(attack)
        queued = board.pending_chain.queued_action
        self.assertIn('sun_wheel_blast', (queued.payload.get('skill_code'), queued.payload.get('origin_skill_code')))
        self.assertCountEqual(set(queued.target_unit_ids) - {wheel.unit_id}, [evader.unit_id, witness.unit_id, ally.unit_id])
        self.evade_east(board, evader)
        self.evidence(evader_hp=evader.current_hp, new_entrant_hp=entrant.current_hp,
                      remaining_enemy_hp=witness.current_hp, ally_hp=ally.current_hp,
                      new_entrant_position=entrant.position.to_dict(),
                      areas=sum(isinstance(area, WheelBurnArea) for area in board.field_effects),
                      relevant_events=board.logs[-15:])
        self.assertEqual((evader.position, entrant.position), (Position(11, 5), Position(10, 5)))
        self.assertEqual((evader.current_hp, entrant.current_hp, witness.current_hp, ally.current_hp),
                         (10, 10, 9.5, 9.5))
        self.assertEqual(sum(isinstance(area, WheelBurnArea) for area in board.field_effects), 1)

    def formal_enemy_turn_end_burn_only_hits_original_enemies_still_inside(self):
        board, owner, wheel, evader, entrant, witness, other, ally, attack = self.strike_board()
        self.play(board, attack)
        self.assertEqual((evader.current_hp, entrant.current_hp, witness.current_hp, ally.current_hp),
                         (9.5, 10, 9.5, 9.5))
        self.advance(board, other)
        self.assertIs(board.current_turn_unit(), other)
        self.assertEqual((evader.current_hp, witness.current_hp), (9.5, 9.5))
        evader.current_mana = 0.5
        wheel.traits.append(WheelEntrant(evader, entrant, 'effect_code', 'sun_wheel_burn').bind(wheel))
        board.perform_action({'type': 'end_turn'})
        queued = board.pending_chain.queued_action
        self.assertEqual(queued.payload.get('effect_code'), 'sun_wheel_burn')
        self.assertCountEqual(queued.target_unit_ids, [evader.unit_id, witness.unit_id])
        self.evade_east(board, evader)
        self.evidence(queued_source=queued.actor_id, evader_hp=evader.current_hp, new_entrant_hp=entrant.current_hp,
                      remaining_enemy_hp=witness.current_hp, unhurt_ally=ally.current_hp,
                      true_recipient_was_free_to_evade=evader.position.to_dict(),
                      relevant_events=board.logs[-15:])
        self.assertEqual((evader.position, entrant.position), (Position(11, 5), Position(10, 5)))
        self.assertEqual((evader.current_hp, entrant.current_hp, witness.current_hp, ally.current_hp),
                         (9.5, 10, 9, 9.5))
        self.assertIs(board.current_turn_unit(), evader)
        self.play(board, {'type': 'end_turn'})
        self.assertEqual((evader.current_hp, entrant.current_hp, witness.current_hp, ally.current_hp),
                         (9.5, 9.5, 8.5, 9.5))

    def placement_query_does_not_allocate_summon_id_or_consume_randomness(self):
        owner, enemy = [create_hero(code, side) for code, side in (('excel_r211', 1), ('bard', 2))]
        board = self.arena([(owner, 6, 6), (enemy, 15, 15)], (owner, enemy))
        skill = owner.get_skill('sun_wheel_summon')
        before = _id_state(), random.getstate(), board.chess_rng.getstate()
        first = skill.preview(board, owner)
        second = board.skill_action_entry(owner, skill)['preview']
        self.assertTrue(first['cells'])
        self.assertEqual(first, second)
        after = _id_state(), random.getstate(), board.chess_rng.getstate()
        self.evidence(unit_id_counter_before=before[0], unit_id_counter_after=after[0],
                      legal_anchors=first['cells'], random_unchanged=before[1:] == after[1:])
        self.assertEqual(after[0], before[0])
        self.assertTrue(before[1:] == after[1:])

    def placement_uses_in_range_anchor_and_rejects_any_blocked_body_cell(self):
        owner, enemy = [create_hero(code, side) for code, side in (('excel_r211', 1), ('bard', 2))]
        board = self.arena([(owner, 6, 6), (enemy, 15, 15)], (owner, enemy))
        skill = owner.get_skill('sun_wheel_summon')
        actual = Position(8, 6)
        out_of_range = Position(3, 6)
        blocked = Position(8, 4)
        board.blocked_cells.add((10, 4))
        preview = board.skill_action_entry(owner, skill)['preview']
        anchors = board.payload_positions(preview, 'cells')
        self.evidence(valid_in_range_gap=actual.to_dict(), old_out_of_range=out_of_range.to_dict(),
                      blocked_anchor=blocked.to_dict(), actual_preview=preview['cells'])
        self.assertIn(actual, anchors)
        self.assertNotIn(out_of_range, anchors)
        self.assertNotIn(blocked, anchors)
        for rejected in (out_of_range, blocked):
            with self.assertRaises(ActionError):
                board.perform_action(self.skill(owner, skill.code, x=rejected.x, y=rejected.y))
        wheel = self.summon(board, owner, x=actual.x, y=actual.y)
        self.assertEqual(set(board.unit_cells(wheel)), {Position(x, y) for x in range(8, 11) for y in range(6, 9)})
        self.assertFalse(skill.can_use(board, owner)[0])

    def true_board_edge_can_clip_four_cell_shape_but_local_sunlight_cannot(self):
        owner, enemy, outside, reserve = [create_hero(code, side) for code, side in
                                          (('excel_r211', 1), ('bard', 2), ('bard', 2), ('bard', 1))]
        board = self.arena([(owner, 3, 3), (enemy, 0, 1), (outside, 12, 4), (reserve, 16, 16)],
                           (owner, enemy, outside, reserve))
        enemy.current_hp = enemy.max_health = 10
        enemy.base_stats.defense, enemy.current_mana = 5, 0
        wheel = self.summon(board, owner, x=1, y=4)
        self.advance(board, enemy)
        self.advance(board, owner)
        skill = wheel.get_skill('sun_wheel_blast')
        clipped = [Position(x, y) for x in range(2) for y in range(4)]
        inland = [Position(x, y) for x in range(8, 10) for y in range(4, 8)]
        payload = self.skill(wheel, skill.code, cells=[cell.to_dict() for cell in clipped])
        malformed = self.skill(wheel, skill.code, cells=[cell.to_dict() for cell in inland])
        patterns = [set(cells) for cells in skill.patterns(board, wheel)]
        self.evidence(clipped_in_preview=set(clipped) in patterns, inland_in_preview=set(inland) in patterns)
        self.assertTrue(set(clipped) in patterns)
        self.assertNotIn(set(inland), patterns)
        with self.assertRaises(ActionError):
            board.perform_action(malformed)
        self.play(board, payload)
        self.assertEqual((enemy.current_hp, outside.current_hp, skill.uses_this_turn), (9.5, outside.max_health, 1))

    def second_identical_blast_leaves_one_burn_per_enemy_turn_end(self):
        board, owner, wheel, evader, _, witness, other, ally, attack = self.strike_board()
        self.play(board, attack)
        self.advance(board, owner)
        self.assertTrue(wheel.can_take_turn_actions(board))
        self.play(board, attack)
        with self.assertRaises(ActionError):
            board.perform_action(attack)
        self.advance(board, other)
        start = (evader.current_hp, witness.current_hp, ally.current_hp)
        self.play(board, {'type': 'end_turn'})
        lost = [previous - target.current_hp for previous, target in zip(start, (evader, witness, ally))]
        areas = [field for field in board.field_effects if isinstance(field, WheelBurnArea)]
        declared = set(board.payload_positions(attack, 'cells'))
        covered = {cell for area in areas for cell in area.cells}
        self.evidence(identical_actual_areas=len(areas), lost_by_each=lost,
                      same_declared_cells=covered == declared, unique_covered_cells=len(covered))
        self.assertEqual(len(areas), 1)
        self.assertEqual(covered, declared)
        self.assertEqual(lost, [0.5, 0.5, 0])

    def two_partly_overlapping_real_burn_regions_merge_without_losing_exclusive_cells(self):
        board, owner, wheel, evader, right, witness, other, ally, attack = self.strike_board()
        left = create_hero('bard', 2)
        board.add_unit(left, Position(7, 4))
        left.current_hp = left.max_health = 10
        left.base_stats.defense, left.current_mana = 5, 0
        self.play(board, attack)
        self.advance(board, owner)
        shifted = self.skill(wheel, 'sun_wheel_blast',
                             cells=[dict(x=x, y=y) for x in range(8, 12) for y in range(4, 8)])
        self.play(board, shifted)
        self.advance(board, other)
        targets = (left, evader, witness, right, ally)
        start = [target.current_hp for target in targets]
        self.play(board, {'type': 'end_turn'})
        lost = [previous - target.current_hp for previous, target in zip(start, targets)]
        areas = [field for field in board.field_effects if isinstance(field, WheelBurnArea)]
        first = set(board.payload_positions(attack, 'cells'))
        second = set(board.payload_positions(shifted, 'cells'))
        covered = {cell for field in areas for cell in field.cells}
        self.evidence(actual_overlap_cells=len(first & second), actual_merged_areas=len(areas),
                      unique_covered_cells=len(covered), actual_hp_loss_left_overlap_overlap_right_ally=lost)
        self.assertEqual(len(first & second), 12)
        self.assertEqual(len(areas), 1)
        self.assertEqual(covered, first | second)
        self.assertEqual(lost, [0.5, 0.5, 0.5, 0.5, 0])

    def overlap_counts_unique_body_cells_and_consolidates_legacy_areas(self):
        branches = []
        for legacy in (False, True):
            board, owner, wheel, _, _, _, other, _, first = self.strike_board()
            large = create_hero('excel_r232', 2)
            board.add_unit(large, Position(7, 6))
            large.current_hp = large.max_health = 20
            large.base_stats.defense, large.current_mana = 7, 0
            second = self.skill(wheel, 'sun_wheel_blast',
                                cells=[dict(x=x, y=y) for x in range(8, 12) for y in range(4, 8)])
            first_cells = board.payload_positions(first, 'cells')
            second_cells = board.payload_positions(second, 'cells')
            self.assertEqual([board.unit_hit_count_for_cells(large, cells) for cells in
                              (first_cells, second_cells)], [4, 2])
            self.play(board, first)
            self.advance(board, owner)
            self.play(board, second)
            self.advance(board, other)
            if legacy:
                # Older battle state stored each actual cast as a separate field.
                for field in [effect for effect in board.field_effects if isinstance(effect, WheelBurnArea)]:
                    board.remove_field_effect(field)
                for cells in (first_cells, second_cells):
                    board.field_effects.append(WheelBurnArea(wheel.unit_id, cells))
            before = large.current_hp
            self.play(board, {'type': 'end_turn'})
            remaining = [field for field in board.field_effects if isinstance(field, WheelBurnArea)]
            self.assertEqual((before - large.current_hp, len(remaining)), (1, 1))
            branches.append(dict(loaded_legacy_split_fields=legacy, distinct_body_cells=4,
                                 hp_loss=before - large.current_hp, remaining_fields=len(remaining)))
        self.evidence(branches=branches)

    def separate_real_wheels_keep_independent_burn_sources(self):
        first_owner, second_owner = (create_hero('excel_r211', 1) for _ in range(2))
        witness, other = (create_hero('bard', 2) for _ in range(2))
        board = self.arena([(first_owner, 3, 3), (second_owner, 3, 10), (witness, 8, 6), (other, 16, 15)],
                           (first_owner, second_owner, other, witness))
        witness.current_hp = witness.max_health = 20
        witness.base_stats.defense, witness.current_mana = 5, 0
        first = self.summon(board, first_owner)
        self.advance(board, second_owner)
        self.play(board, self.skill(second_owner, 'sun_wheel_summon', x=4, y=8))
        second = next(unit for unit in board.all_units() if unit.summoner_id == second_owner.unit_id)
        cells = [dict(x=x, y=y) for x in range(7, 11) for y in range(5, 9)]
        for owner, wheel in ((first_owner, first), (second_owner, second)):
            self.advance(board, owner)
            self.play(board, self.skill(wheel, 'sun_wheel_blast', cells=cells))
        self.advance(board, other)
        before = witness.current_hp
        recent = len(board.logs)
        self.play(board, {'type': 'end_turn'})
        fields = [field for field in board.field_effects if isinstance(field, WheelBurnArea)]
        sources = [field.source_unit_id for field in fields]
        hits = [entry for entry in board.logs[recent:] if entry == f'{witness.name} 受到 0.5 点伤害。']
        self.evidence(sources=sources, hits=hits, hp_loss=before - witness.current_hp)
        self.assertCountEqual(sources, [first.unit_id, second.unit_id])
        self.assertEqual(len(hits), 2)
        self.assertEqual(before - witness.current_hp, 1)

    def actual_browser_completes_wheel_pattern_and_submits_the_exact_attack_area(self):
        board, _, wheel, evader, entrant, witness, _, ally, attack = self.strike_board()
        view, hashes = TridentInputEdges.browser_targeting(wheel.unit_id)
        skill = wheel.get_skill('sun_wheel_blast')
        entry = board.skill_action_entry(wheel, skill)
        self.assertTrue(entry['available'])
        self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
        view.eval('selectAction(...' + json.dumps([entry, wheel.unit_id]) + ')')
        first, *remainder = attack['cells']
        view.eval(f"onBoardClick({first['x']}, {first['y']}, null)")
        self.assertFalse(view.eval('canCompleteTargetSelection()'))
        view.eval('clickConfirm()')
        self.assertEqual(view.eval('submissions.length'), 0)
        view.eval('onBoardClick(19, 19, null)')
        self.assertEqual(json.loads(view.eval('JSON.stringify(stagedPatternCells())')), [first])
        for cell in remainder:
            view.eval(f"onBoardClick({cell['x']}, {cell['y']}, null)")
        self.assertEqual(json.loads(view.eval('JSON.stringify(stagedPatternCells())')), attack['cells'])
        self.assertTrue(view.eval('canCompleteTargetSelection()'))
        view.eval('clickConfirm()')
        actual = json.loads(view.eval('JSON.stringify(submissions[0])'))
        self.assertEqual(actual, attack)
        queued = board.build_queued_action(actual)
        self.assertCountEqual(queued.target_unit_ids, [evader.unit_id, witness.unit_id, ally.unit_id])
        self.play(board, actual)
        self.assertEqual((evader.current_hp, witness.current_hp, ally.current_hp, entrant.current_hp),
                         (9.5, 9.5, 9.5, 10))
        self.evidence(staged_real_browser_payload=actual, exact_selected_cells=16,
                      enemy_friend_hp_loss=[0.5, 0.5, 0.5], ignored_off_board_pattern_click=True,
                      source_sha256=hashes)

    def true_piercing_attack_offers_altar_wall_but_keeps_its_independent_skill_effect(self):
        outcomes = []
        for paid in (False, True):
            owner, enemy = [create_hero(code, side) for code, side in (('excel_r211', 1), ('excel_r199', 2))]
            board = self.arena([(enemy, 5, 5), (owner, 6, 5)], (enemy, owner))
            owner.current_hp, owner.current_mana, owner.shields = 6, 1.5, 1
            action = self.skill(enemy, 'ogre_tripwire', target_unit_id=owner.unit_id)
            self.assertTrue(board.build_queued_action(action).payload['ignore_shield'])
            board.perform_action(action)
            self.assertIn('sky_sacrifice_wall', {option.action_code
                                                 for option in board.pending_chain.options_by_unit[owner.unit_id]})
            if paid:
                board.perform_action(dict(type='chain_react', unit_id=owner.unit_id, action_code='sky_sacrifice_wall',
                                          target_unit_id=owner.unit_id))
                self.assertIn('sky_sacrifice_wall', board.pending_damage_choice['choice_context'])
                board.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='decline'))
            self.settle(board)
            self.assertTrue(owner.has_status('绊马索禁移'))
            self.assertEqual(owner.current_hp, 6)
            self.assertEqual(owner.current_mana, 0 if paid else 1.5)
            outcomes.append(dict(paid=paid, magic_pierce_still_applied=True, remaining_mana=owner.current_mana))
        self.evidence(actual_branches=outcomes)
