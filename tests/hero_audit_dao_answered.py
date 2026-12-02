"""Answered R162 summoned sword geometry on real declarations and Standard AI."""

import gzip
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_dao_sword import DaoSwordAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.ai_types import difficulty_profile
from wujiang.tools.ai_stress import atomic_json


class DaoAnsweredAudit(DaoSwordAudit):
    @staticmethod
    def line(sword, *cells):
        return dict(type='attack', unit_id=sword.unit_id, cells=[cell.to_dict() for cell in cells])

    @staticmethod
    def pattern_key(cells):
        return tuple((cell['x'], cell['y']) for cell in cells)

    def summon_for_next_own_slot(self, dao_cell, sword_cell, placements):
        dao = create_hero('excel_r162', 1)
        battle = self.make_board([(dao, dao_cell.x, dao_cell.y), *placements], (dao, placements[0][0]))
        filler = next(unit for unit in battle.all_units() if unit.hero_code == 'elite_soldier')
        battle.remove_unit(filler)
        summon = self.summon(dao, sword_cell.x, sword_cell.y)
        battle.perform_action(summon)
        self.settle(battle)
        sword, = self.swords(battle, dao)
        self.assertEqual((sword.position, sword.summoner_id), (sword_cell, dao.unit_id))
        self.assertFalse(sword.turn_ready)
        self.end_turn(battle)
        self.advance(battle, dao)
        self.assertTrue(dao.turn_ready and sword.turn_ready)
        return battle, dao, sword

    def prepare_diagonal_board(self):
        near, far, foil = (create_hero('bard', 2) for _ in range(3))
        battle, dao, sword = self.summon_for_next_own_slot(core.Position(3, 5), core.Position(4, 5),
                                                          [(near, 5, 4), (far, 6, 4), (foil, 2, 5)])
        for target in (near, far, foil):
            target.current_mana = target.shields = target.dodge_charges = 0
            target.base_stats.defense = 2
            target.current_hp = 3
        return battle, dao, sword, near, far, foil

    def summoned_sword_selects_adjacent_origin_with_a_real_two_cell_line(self):
        battle, dao, sword, near, far, foil = self.prepare_diagonal_board()
        self.assertEqual((sword.base_stats.attack_range, sword.targeting_range()), (1, 1))
        self.assertEqual(tuple(battle.distance_between_units(sword, target) for target in (near, far)), (1, 2))
        first, second = near.position, far.position
        action = next(row for row in battle.action_snapshot_for(sword)['actions'] if row['code'] == 'attack')
        supplied = self.line(sword, first, second)
        listed = {self.pattern_key(pattern) for pattern in action['preview']['selection']['patterns']}
        self.assertIn(self.pattern_key(supplied['cells']), listed)
        invalid = (
            self.attack(sword, near), self.attack(sword, far), self.line(sword, first), self.line(sword, second, first),
            self.line(sword, second, core.Position(7, 4)), self.line(sword, first, core.Position(7, 4)),
        )
        observations = dict(range=sword.targeting_range(), rejected=[], line=supplied, preview_patterns=len(listed))
        for request in invalid:
            with self.assertRaises(core.ActionError):
                battle.perform_action(request)
            self.assertEqual((sword.attacks_used, dao.turn_ready, near.current_hp, far.current_hp), (0, True, 3, 3))
            observations['rejected'].append(request)
        declared = battle.build_queued_action(supplied)
        self.assertCountEqual(declared.target_cells, [first, second])
        self.assertCountEqual(declared.target_unit_ids, [near.unit_id, far.unit_id])
        battle.perform_action(supplied)
        self.settle(battle)
        self.assertEqual((near.current_hp, far.current_hp, foil.current_hp, sword.attacks_used), (2, 2, 3, 1))
        self.assertFalse(dao.turn_ready)
        observations['line_result'] = dict(recipients=declared.target_unit_ids, hp=[near.current_hp, far.current_hp],
                                           foil_hp=foil.current_hp, owner_ready=dao.turn_ready)
        atomic_json(Path('outcome.json'), observations)

        edge = create_hero('bard', 2)
        edge.current_hp, edge.current_mana, edge.base_stats.defense = 3, 0, 2
        edge_board, _, edge_sword = self.summon_for_next_own_slot(core.Position(2, 5), core.Position(1, 5),
                                                               [(edge, 0, 5)])
        # The same vector would be two cells long on a larger board.
        self.assertFalse(edge_board.in_bounds(core.Position(-1, 5)))
        edge_line = self.line(edge_sword, edge.position)
        edge_declared = edge_board.build_queued_action(edge_line)
        self.assertEqual((edge_declared.target_cells, edge_declared.target_unit_ids), ([edge.position], [edge.unit_id]))
        edge_board.perform_action(edge_line)
        self.settle(edge_board)
        self.assertEqual((edge.current_hp, edge_sword.attacks_used), (2, 1))
        atomic_json(Path('outcome.json'), observations | dict(clipped=dict(action=edge_line, hp=edge.current_hp)))

    def standard_line_candidates_share_the_parent_attack_allowance(self):
        battle, dao, sword, near, far, foil = self.prepare_diagonal_board()
        dao.cannot_use_skills, dao.cannot_move, sword.cannot_move = True, True, True
        foil.base_stats.defense = 999
        near.current_hp = far.current_hp = 0.25
        action = next(row for row in battle.action_snapshot_for(sword)['actions'] if row['code'] == 'attack')
        listed = {self.pattern_key(pattern) for pattern in action['preview']['selection']['patterns']}
        control = self.line(sword, near.position, far.position)
        self.save_board(battle, sword, '30单位。斜邻作起点的唯一一线可实际同时击破两名敌军，验证人剑互斥。')

        def settle(world, payload):
            master, blade = [world.get_unit(unit.unit_id) for unit in (dao, sword)]
            chosen = world.build_queued_action(payload)
            self.assertCountEqual(chosen.target_unit_ids, [near.unit_id, far.unit_id])
            world.perform_action(payload)
            self.settle(world)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (near, far)))
            self.assertEqual((blade.attacks_used, master.attacks_used, master.turn_ready), (1, 0, False))
            denied = self.attack(master, world.get_unit(foil.unit_id))
            with self.assertRaises(core.ActionError):
                world.perform_action(denied)
            return dict(defeated=sorted(chosen.target_unit_ids), body_ready=master.turn_ready,
                        sword_attacks=blade.attacks_used, rejected_body_attack=denied)

        manual = settle(battle, control)
        formal = self.restore_answered_board()
        source = formal.get_unit(sword.unit_id)
        profile = difficulty_profile('standard')
        raw = ai.attack_payloads_for_action(formal, source, action)
        self.assertTrue(all('target_unit_id' not in payload for payload in raw))
        self.assertEqual({self.pattern_key(payload['cells']) for payload in raw}, listed)
        start_wall, start_cpu = perf_counter(), process_time()
        candidates = ai.build_attack_candidates(formal, source, action, profile)
        skill_timing = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        self.assertTrue(candidates)
        candidate_shapes = {self.pattern_key(candidate.payload['cells']) for candidate in candidates}
        self.assertTrue(candidate_shapes.issubset(listed))
        self.assertIn(self.pattern_key(control['cells']), candidate_shapes)
        self.assertTrue(all('target_unit_id' not in candidate.payload for candidate in candidates))
        for candidate in candidates:
            formal.build_queued_action(candidate.payload)
        start_wall, start_cpu = perf_counter(), process_time()
        selected, _ = ai.choose_turn_bundle_action(formal, list(formal.current_turn_bundle_units()), 'standard')
        full_timing = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        self.assertEqual((selected.get('type'), selected.get('unit_id'), selected.get('cells')),
                         ('attack', sword.unit_id, control['cells']))
        actual = settle(formal, selected)
        self.assertEqual(actual, manual)

        opposite = self.restore_answered_board()
        opposite_dao, opposite_sword, opposite_foil = [opposite.get_unit(unit.unit_id) for unit in (dao, sword, foil)]
        body_attack = self.attack(opposite_dao, opposite_foil)
        opposite.perform_action(body_attack)
        self.settle(opposite)
        self.assertEqual((opposite_dao.attacks_used, opposite_sword.attacks_used, opposite_sword.turn_ready), (1, 0, False))
        with self.assertRaises(core.ActionError):
            opposite.perform_action(control)
        atomic_json(Path('outcome.json'), dict(manual=control, manual_result=manual, standard_choice=selected,
                    standard_result=actual, preview_patterns=len(listed), generated_patterns=len(raw),
                    candidates=sorted(candidate_shapes), reverse_body_attack=body_attack,
                    reverse_sword_ready=opposite_sword.turn_ready, refused_sword_attack=control))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(opposite.units),
                    verified_components=['dao_sword'], seed=self.audit_spec['seed'], selection=selected,
                    candidates=len(candidates), samples_wall_cpu_ms=[full_timing], component_wall_cpu_ms=skill_timing))

    @staticmethod
    def restore_answered_board():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
