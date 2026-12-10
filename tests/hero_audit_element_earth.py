"""Formal Earth Walker choices, clone visibility, and full standard AI."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer
from wujiang.tools import ai_stress_state as snapshots
from wujiang.tools.ai_stress import atomic_json


class ElementEarthAudit(MirrorCommonAudit):
    @staticmethod
    def copies(board, actor):
        return [unit for unit in board.all_units()
                if unit.is_clone and unit.summoner_id == actor.unit_id]

    def cast(self, actor, cells):
        return self.skill(actor, 'earth_walker', cells=[cell.to_dict() for cell in cells])

    def three_distinct_clones_follow_real_swap_and_own_turn_lifecycle(self):
        origin = core.Position(1, 4)
        cells = [core.Position(2, 4), core.Position(2, 3), core.Position(2, 5)]
        records = []
        for seed, swapped in ((1, True), (2, False)):
            with self.subTest(seed=seed):
                hunter, enemy, ally = (create_hero(code, side) for code, side in (
                    ('element_hunter', 1), ('bard', 2), ('elite_soldier', 1)))
                board = self.make_board([(hunter, 1, 4), (enemy, 1, 5), (ally, 2, 9)],
                                        (hunter, enemy, ally))
                hunter.current_hp, hunter.current_mana = 0.75, 3
                form = hunter.get_skill('earth_walker')
                view = battle_state_for_viewer(board, hunter.player_id)
                public_actions = next(unit['actions']['actions'] for unit in view['active_units']
                                      if unit['unit_id'] == hunter.unit_id)
                preview = next(action['preview'] for action in public_actions if action['code'] == form.code)
                self.assertEqual((preview['selection']['mode'], preview['selection']['required_cells']),
                                 ('pattern_cells', 3))
                self.assertTrue(all(cell.to_dict() in preview['cells'] for cell in cells))
                for invalid in (cells[:1], [cells[0], cells[0], cells[2]], [*cells[:2], origin],
                                [*cells[:2], core.Position(5, 4)], [*cells, core.Position(3, 4)]):
                    with self.assertRaises(core.ActionError):
                        board.perform_action(self.cast(hunter, invalid))
                self.assertEqual((self.copies(board, hunter), form.uses_this_turn, hunter.current_mana), ([], 0, 3))

                random.seed(seed)
                self.play(board, self.cast(hunter, cells))
                copies = self.copies(board, hunter)
                self.assertEqual(len(copies), 3)
                self.assertEqual({unit.position for unit in [hunter, *copies]}, {origin, *cells})
                self.assertEqual(hunter.position != origin, swapped)
                self.assertEqual(sum(unit.position == origin for unit in copies), int(swapped))
                self.assertEqual((hunter.current_mana, form.uses_this_turn, hunter.turn_ready), (3, 1, False))
                self.assertTrue(all(unit.can_take_turn_actions(board) and unit.cannot_attack
                                    and unit.cannot_use_skills for unit in copies))
                with self.assertRaises(core.ActionError):
                    board.perform_action(dict(type='move', unit_id=hunter.unit_id, x=0, y=4))

                enemy_view = {unit['id']: unit for unit in battle_state_for_viewer(board, enemy.player_id)['units']}
                own_view = {unit['id']: unit for unit in battle_state_for_viewer(board, hunter.player_id)['units']}
                stable_fields = ('name', 'hero_code', 'is_clone', 'hp', 'mana', 'max_mana', 'skills', 'traits')
                visible_source = enemy_view[hunter.unit_id]
                for copy in copies:
                    self.assertTrue(own_view[copy.unit_id]['is_clone'])
                    self.assertEqual([enemy_view[copy.unit_id][field] for field in stable_fields],
                                     [visible_source[field] for field in stable_fields])

                copy = copies[0]
                with self.assertRaises(core.ActionError):
                    board.perform_action(dict(type='attack', unit_id=copy.unit_id, target_unit_id=enemy.unit_id))
                with self.assertRaises(core.ActionError):
                    board.perform_action(self.skill(copy, 'shensu'))
                landing = core.Position(copy.position.x - 1 if copy.position.x == 1 else 3, copy.position.y)
                self.play(board, dict(type='move', unit_id=copy.unit_id, **landing.to_dict()))
                self.assertEqual((copy.position, copy.normal_move_actions_used), (landing, 1))
                created = [unit.unit_id for unit in copies]
                self.play(board, {'type': 'end_turn'})
                self.assertIs(board.current_turn_unit(), enemy)
                self.assertTrue(set(created) <= set(board.units))
                self.advance(board, hunter)
                self.assertFalse(set(created) & set(board.units))
                self.assertTrue(hunter.can_take_turn_actions(board))
                records.append(dict(seed=seed, swapped=swapped, new_cells=[cell.to_dict() for cell in cells],
                                    copies=created, clone_landing=landing.to_dict(), expired=True))
        atomic_json(Path('outcome.json'), dict(replays=records))

    def standard_uses_earth_walker_after_an_effective_attack_is_spent(self):
        hunter, enemy = create_hero('element_hunter', 1), create_hero('bard', 2)
        board = self.make_board([(hunter, 5, 5), (enemy, 6, 5)], (hunter, enemy))
        hunter.current_hp, hunter.current_mana = 0.25, 0
        enemy.current_mana, enemy.base_stats.attack = 0, 6
        hunter.normal_move_actions_used = hunter.normal_move_actions_per_turn()
        for code in ('complete_burn', 'blizzard', 'plant_growth'):
            hunter.get_skill(code).uses_this_turn = 1
        hunter.get_skill('water_wave').cooldown_remaining = 1
        hunter.get_skill('thunder_god').uses_this_battle = 1

        control = snapshots.loads(snapshots.dumps(board))
        manual_enemy = control.get_unit(enemy.unit_id)
        original_hp = enemy.current_hp
        attack = dict(type='attack', unit_id=hunter.unit_id, target_unit_id=enemy.unit_id)
        self.play(control, attack)
        self.assertLess(manual_enemy.current_hp, original_hp)

        selected, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        self.assertEqual((selected.get('type'), selected.get('target_unit_id')), ('attack', enemy.unit_id))
        self.play(board, selected)
        self.assertEqual(enemy.current_hp, manual_enemy.current_hp)
        self.assertEqual(hunter.attacks_used, hunter.attack_actions_per_turn())
        self.assertEqual(board.distance_between_units(hunter, enemy), 1)
        self.save_board(board, hunter, '已真实攻击且用完普通行动，低血元素猎人可用土行者应对近旁敌人')

        legal = [core.Position(4, 5), core.Position(5, 4), core.Position(5, 6)]
        self.play(board, self.cast(hunter, legal))
        self.assertEqual((len(self.copies(board, hunter)), hunter.turn_ready), (3, False))
        restored = self.restore()
        actor = restored.get_unit(hunter.unit_id)
        choice, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        self.assertEqual(choice.get('skill_code'), 'earth_walker')
        locations = restored.payload_positions(choice, 'cells')
        self.assertEqual(len(set(locations)), 3)
        self.play(restored, choice)
        clones = self.copies(restored, actor)
        self.assertEqual((len(clones), actor.turn_ready, actor.current_mana), (3, False, 0))
        self.assertEqual({unit.position for unit in [actor, *clones]}, {core.Position(5, 5), *locations})
        self.assertTrue(all(unit.can_take_turn_actions(restored) for unit in clones))
        clone = clones[0]
        landing = restored.reachable_positions(clone, max_distance=1)[0]
        movement = dict(type='move', unit_id=clone.unit_id, **landing.to_dict())
        actual_units = len(restored.all_units())
        wall_start, cpu_start = perf_counter(), process_time()
        self.play(restored, movement)
        elapsed = [(perf_counter() - wall_start) * 1000, (process_time() - cpu_start) * 1000]
        self.assertEqual((clone.position, clone.normal_move_actions_used), (landing, 1))
        atomic_json(Path('outcome.json'), dict(first_standard=selected, hp_removed=original_hp - enemy.current_hp,
                    later_standard=choice, established_clone_ids=[unit.unit_id for unit in clones], clone_move=movement))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=actual_units, candidates=1,
                    seed=self.audit_spec['seed'], verified_components=['ElementHunterClone'], action=movement,
                    selection='三分身登场后的正式一格移动', samples_wall_cpu_ms=[elapsed]))
