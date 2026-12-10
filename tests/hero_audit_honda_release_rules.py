"""R212 native entry, permanent release, paid replacements and turn limits."""

from pathlib import Path
import random

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class HondaReleaseRules(MirrorCommonAudit):
    def open_board(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=18, height=18)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        return board

    def arena(self, pieces, order):
        board = self.open_board()
        for unit, cell in pieces:
            board.add_unit(unit, Position(*cell))
        self.start(board, order)
        return board

    def start(self, board, order):
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])

    @staticmethod
    def evidence(**data):
        atomic_json(Path('outcome.json'), data)

    @staticmethod
    def strike(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def movement(actor, position):
        return dict(type='move', unit_id=actor.unit_id, **position.to_dict())

    @staticmethod
    def stats(actor):
        return (actor.stat('attack'), actor.stat('defense'), actor.stat('speed'),
                actor.targeting_range(), actor.max_mana())

    def release(self, board, owner, selected):
        self.play(board, self.skill(owner, 'honda_limit_release', **selected.to_dict()))

    def true_two_by_two_start_and_permanent_old_cell_selection_preserve_resources_and_raise_cap(self):
        owner, ally, enemy = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('bard', 1), ('bard', 2)))
        board = self.open_board()
        with self.assertRaises(ActionError):
            board.add_unit(owner, Position(17, 4))
        board.blocked_cells.add((5, 5))
        with self.assertRaises(ActionError):
            board.add_unit(owner, Position(4, 4))
        board.blocked_cells.remove((5, 5))
        board.add_unit(owner, Position(4, 4))
        board.add_unit(ally, Position(3, 5))
        board.add_unit(enemy, Position(12, 5))
        self.start(board, (owner, ally, enemy))
        self.assertEqual(self.stats(owner), (4, 5, 3, 1, 0))
        self.assertEqual(set(board.unit_cells(owner)), {Position(x, y) for x in (4, 5) for y in (4, 5)})
        self.assertEqual((owner.player_id, owner.attack_actions_per_turn(),
                          owner.normal_move_actions_per_turn(), owner.has_flying), (1, 1, 1, True))
        self.assertEqual(set(owner.skill_map()),
                         {'strong_drill', 'ion_shield', 'sengoku_charge', 'sengoku_roar', 'honda_limit_release'})
        owner.current_hp = 2
        owner.max_health = 4
        unchanged = (owner.unit_id, owner.player_id, owner.max_health, owner.current_hp)
        owner.add_status(StatModifierStatus('已有外部魔上限变化', mana_delta=2), source=ally)
        self.assertEqual(owner.gain_mana(1.25), 1.25)
        skill = owner.get_skill('honda_limit_release')
        original_cells = set(board.unit_cells(owner))
        blocked, selected, freed = Position(4, 4), Position(5, 5), Position(4, 5)
        board.blocked_cells.add((blocked.x, blocked.y))
        self.assertFalse(board.can_place_unit(ally, freed, ignore=ally, mover=ally))
        preview = {Position(**cell) for cell in skill.preview(board, owner)['cells']}
        self.assertEqual(preview, original_cells - {blocked})
        self.assertEqual(set(board.unit_cells(owner)), original_cells)
        for disallowed in (blocked, Position(6, 5)):
            with self.assertRaises(ActionError):
                board.perform_action(self.skill(owner, skill.code, **disallowed.to_dict()))
        self.assertEqual((owner.current_mana, skill.uses_this_battle), (1.25, 0))
        self.release(board, owner, selected)
        self.assertEqual((board.unit_cells(owner), owner.position), ([selected], selected))
        self.assertEqual((owner.unit_id, owner.player_id, owner.max_health, owner.current_hp), unchanged)
        self.assertEqual((self.stats(owner), owner.current_mana), ((6, 4, 5, 2, 7), 6.25))
        self.assertFalse(owner.has_flying)
        self.assertEqual((skill.uses_this_battle, owner.attack_actions_per_turn(), owner.normal_move_actions_per_turn()),
                         (1, 3, 2))
        self.assertIn('已有外部魔上限变化', {status.name for status in owner.statuses})
        self.advance(board, ally)
        self.play(board, self.movement(ally, freed))
        self.assertEqual((ally.position, owner.current_hp, owner.current_mana), (freed, 2, 6.25))
        self.advance(board, owner)
        self.assertEqual((owner.current_hp, owner.current_mana, owner.max_mana()), (2.25, 7, 7))
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(owner, skill.code, **selected.to_dict()))
        self.assertEqual((owner.current_hp, owner.current_mana, skill.uses_this_battle,
                          board.unit_cells(owner), owner.has_flying), (2.25, 7, 1, [selected], False))
        self.evidence(exact_native_footprint='2×2', occupied_corner_cannot_be_entered_before_shrink=True,
                      legal_original_choices=[cell.to_dict() for cell in sorted(preview, key=lambda p: (p.y, p.x))],
                      occupied_old_cell_reused=freed.to_dict(), last_stats=self.stats(owner),
                      immediate_current_mana=6.25, new_max_mana=7, owner_turn_recovers_and_clamps=True,
                      stable_id_and_life=True, once_per_battle=True, marked_as_ultimate=skill.is_ultimate)
        self.assertTrue(skill.is_ultimate)

    def native_flight_crosses_terrain_released_walk_cannot_but_paid_leap_and_two_moves_three_attacks_can(self):
        branches = []
        for released in (False, True):
            owner, crossing, target, landing_occupant = (create_hero(code, side) for code, side in (
                ('excel_r212', 1), ('bard', 1), ('bard', 2), ('bard', 1)))
            start, end = Position(5, 5), Position(8, 5)
            board = self.arena([(owner, (5, 5)), (crossing, (7, 5)), (target, (12, 5)), (landing_occupant, (5, 8))],
                               (owner, target, crossing))
            board.special_terrain_cells.update((7, y) for y in range(board.height))
            owner.current_hp, owner.max_health = 2, 4
            crossing.current_mana = target.current_mana = 0
            target.current_hp = target.max_health = 8
            target.base_stats.defense = 5
            walk = self.movement(owner, end)
            if not released:
                self.assertTrue(owner.has_flying)
                self.assertNotIn('fly_leap', owner.skill_map())
                with self.assertRaises(ActionError):
                    board.perform_action(self.movement(owner, crossing.position))
                self.assertEqual((owner.position, owner.normal_move_actions_used), (start, 0))
                self.play(board, walk)
                self.assertEqual((owner.position, len(board.unit_cells(owner)), owner.normal_move_actions_used),
                                 (end, 4, 1))
            else:
                self.release(board, owner, start)
                self.assertFalse(owner.has_flying)
                self.assertFalse(owner.ignore_units_while_moving)
                with self.assertRaises(ActionError):
                    board.perform_action(walk)
                self.assertEqual((owner.position, owner.current_mana, owner.normal_move_actions_used), (start, 5, 0))
                short = self.skill(owner, 'fly_leap', x=7, y=5)
                with self.assertRaises(ActionError):
                    board.perform_action(short)
                with self.assertRaises(ActionError):
                    board.perform_action(self.skill(owner, 'fly_leap', **landing_occupant.position.to_dict()))
                self.assertEqual((owner.position, owner.current_mana), (start, 5))
                self.play(board, self.skill(owner, 'fly_leap', **end.to_dict()))
                self.assertEqual((owner.position, owner.current_mana, owner.normal_move_actions_used), (end, 4, 0))
                with self.assertRaises(ActionError):
                    board.perform_action(self.skill(owner, 'fly_leap', x=11, y=5))
                for x in (9, 10):
                    self.play(board, self.movement(owner, Position(x, 5)))
                with self.assertRaises(ActionError):
                    board.perform_action(self.movement(owner, Position(11, 5)))
                for _ in range(3):
                    self.play(board, self.strike(owner, target))
                with self.assertRaises(ActionError):
                    board.perform_action(self.strike(owner, target))
                self.assertEqual((owner.position, owner.normal_move_actions_used, owner.attacks_used,
                                  target.current_hp, owner.current_hp, owner.current_mana),
                                 (Position(10, 5), 2, 3, 5, 2, 4))
                self.advance(board, target)
                self.assertEqual((owner.current_mana, owner.current_hp), (4, 2))
                self.advance(board, owner)
                self.assertEqual((owner.current_mana, owner.current_hp, owner.normal_move_actions_used,
                                  owner.attacks_used), (5, 2.25, 0, 0))
                self.play(board, self.skill(owner, 'fly_leap', x=10, y=2))
                self.assertEqual((owner.position, owner.current_mana, owner.get_skill('fly_leap').uses_this_turn),
                                 (Position(10, 2), 4, 1))
            branches.append(dict(released=released, position=owner.position.to_dict(), hp=owner.current_hp,
                                 mana=owner.current_mana, victim_hp=target.current_hp))
        self.evidence(branches=branches, actual_native_flight_then_grounded_walk_rejection=True,
                      paid_leap_crosses_same_obstacle=True, separate_two_move_three_attack_clocks=True,
                      both_occupied_landings_rejected=True, next_own_leap_paid_again=True)

    def native_free_ion_becomes_illegal_and_gained_paid_protection_actually_blocks(self):
        branches = []
        for released in (False, True):
            owner, enemy = create_hero('excel_r212', 1), create_hero('bard', 2)
            board = self.arena([(owner, (5, 5)), (enemy, (8, 5))], (owner, enemy))
            owner.current_hp, owner.max_health = 2, 4
            owner.current_mana, enemy.current_mana = 0, 0
            enemy.base_stats.attack = 6
            if released:
                self.release(board, owner, Position(6, 5))
                self.assertTrue({'protection', 'fly_leap', 'large_pierce', 'large_dragon_breath'} <= set(owner.skill_map()))
                drill = self.skill(owner, 'strong_drill',
                                   cells=[dict(x=x, y=5) for x in (7, 8, 9)])
                for invalid in (drill, self.skill(owner, 'sengoku_roar'),
                                self.skill(owner, 'sengoku_charge', direction={'dx': 1, 'dy': 0})):
                    with self.assertRaises(ActionError):
                        board.perform_action(invalid)
                self.assertEqual(owner.current_mana, 5)
            self.advance(board, enemy)
            board.perform_action(self.strike(enemy, owner))
            pending = board.pending_chain
            self.assertEqual(pending.current_unit_id(), owner.unit_id)
            options = {choice.action_code for choice in pending.options_by_unit[owner.unit_id]}
            chosen, barred = ('protection', 'ion_shield') if released else ('ion_shield', 'protection')
            self.assertIn(chosen, options)
            self.assertNotIn(barred, options)
            with self.assertRaises(ActionError):
                board.perform_action(dict(type='chain_react', unit_id=owner.unit_id,
                                          action_code=barred, target_unit_ids=[owner.unit_id]))
            self.play(board, dict(type='chain_react', unit_id=owner.unit_id,
                                  action_code=chosen, target_unit_ids=[owner.unit_id]))
            self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields()),
                             (2, 4, 1) if released else (2, 0, 0))
            branches.append(dict(released=released, actual_shield_skill=chosen, current_hp=owner.current_hp,
                                 remaining_mana=owner.current_mana, residual_shields=owner.total_shields()))
        self.evidence(branches=branches, disabled_zero_cost_active_and_reaction=True)

    def two_gained_large_variants_pay_base_costs_hit_only_their_true_shapes_and_keep_defense_floor(self):
        owner, ray, patch, outside = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.arena([(owner, (5, 5)), (ray, (8, 5)), (patch, (8, 8)),
                            (outside, (9, 8))], (owner, ray, patch, outside))
        for unit in (ray, patch, outside):
            unit.current_hp = unit.max_health = 8
            unit.current_mana = 0
            unit.base_stats.defense = 5
        owner.add_status(StatModifierStatus('已有降守', defense_delta=-4), source=outside)
        self.assertEqual(owner.stat('defense'), 1)
        self.release(board, owner, Position(5, 5))
        self.assertEqual(owner.stat('defense'), 1)
        pierce, breath = (owner.get_skill(code) for code in ('large_pierce', 'large_dragon_breath'))
        self.assertEqual((pierce.mana_cost, pierce.max_uses_per_turn,
                          breath.mana_cost, breath.max_uses_per_turn), (1.5, 2, 2, 2))
        pierce_cells = [Position(x, 5) for x in (6, 7, 8)]
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(owner, pierce.code, cells=[cell.to_dict() for cell in pierce_cells[:2]]))
        self.play(board, self.skill(owner, pierce.code, cells=[cell.to_dict() for cell in pierce_cells]))
        self.assertEqual((owner.current_mana, ray.current_hp, patch.current_hp, outside.current_hp), (3.5, 7, 8, 8))
        breath_cells = [Position(x, y) for x in (6, 7, 8) for y in (6, 7, 8)]
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(owner, breath.code, cells=[cell.to_dict() for cell in breath_cells[:4]]))
        self.play(board, self.skill(owner, breath.code, cells=[cell.to_dict() for cell in breath_cells]))
        self.assertEqual((owner.current_mana, ray.current_hp, patch.current_hp, outside.current_hp), (1.5, 7, 7, 8))
        self.evidence(defense_floor=owner.stat('defense'), exact_three_cell_pierce=True, exact_nine_cell_breath=True,
                      remaining_mana=owner.current_mana, ray_hp=ray.current_hp,
                      far_corner_hp=patch.current_hp, outside_hp=outside.current_hp)
