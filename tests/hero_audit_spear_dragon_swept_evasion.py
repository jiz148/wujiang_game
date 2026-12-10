"""R204 DRDUSH checks real occupied cells when its damage chain resolves."""

import random

from hero_audit_spear_dragon_native_edges import SpearDragonNativeEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero


class SpearDragonSweptEvasion(SpearDragonNativeEdges):
    def swept_damage_is_escaped_only_outside_the_original_area(self):
        def replay(landing=None, *, increase_attack=False):
            spear, evader, large = (create_hero(code, side) for code, side in (
                ('excel_r204', 1), ('excel_r162', 2), ('excel_r197', 2)))
            large.traits.clear()  # Isolate the shared large-body damage rule from splitting.
            edge = Position(8, 4)
            board = self.fixture(
                [(spear, Position(5, 5)), (evader, edge), (large, Position(6, 6))],
                (spear, evader, large),
            )
            spear.base_stats.attack, spear.current_mana = 4, 0
            for target, defense, mana in ((evader, 4, 1), (large, 6, 0)):
                target.base_stats.defense, target.current_mana = defense, mana
                target.current_hp = target.max_health = 10
            random.seed(1)  # A real public 2.
            board.perform_action(self.skill(spear, 'drdush'))
            self.step(board, spear, 6, 5, 1, 2)
            self.step(board, spear, 7, 5, 2, 2)
            pending = board.pending_chain
            self.assertIsNotNone(pending)
            action = pending.queued_action
            self.assertEqual((action.action_type, action.payload.get('effect_code'), pending.current_unit_id()),
                             ('skill_effect', 'drdush_damage', evader.unit_id))
            self.assertCountEqual(action.target_unit_ids, [evader.unit_id, large.unit_id])
            self.assertIn('evasion', {option.action_code for option in pending.options_by_unit[evader.unit_id]})
            self.assertEqual((spear.position, evader.current_hp, large.current_hp),
                             (Position(7, 5), 10, 10))
            area = set(action.target_cells)
            self.assertIn(edge, area)
            self.assertEqual(board.unit_hit_count_for_cells(large, list(area)), 3)
            self.assertEqual([board.unit_hit_count_for_cells(large, board.payload_positions({'cells': step}, 'cells'))
                              for step in action.payload['rush_step_areas']], [2, 3])
            if increase_attack:
                spear.add_status(StatModifierStatus('定向复测攻＋1', attack_delta=1), source=spear)
                self.assertEqual(spear.stat('attack'), 5)
            if landing is None:
                self.play(board, dict(type='chain_skip'))
            else:
                self.play(board, dict(type='chain_react', unit_id=evader.unit_id,
                                      action_code='evasion', **landing.to_dict()))
            actual = dict(
                edge=evader.position.to_dict(), in_original_area=evader.position in area,
                edge_hp=evader.current_hp, edge_mana=evader.current_mana,
                large_hp=large.current_hp, attack_at_damage=spear.stat('attack'),
                original_area=[cell.to_dict() for cell in sorted(area, key=lambda p: (p.y, p.x))],
                log=board.logs[-12:],
            )
            self.assertEqual(evader.position, edge if landing is None else landing)
            self.assertEqual(evader.current_mana, 1 if landing is None else 0.5)
            return actual

        skip = replay()
        outside = replay(Position(9, 4))
        inside = replay(Position(8, 5), increase_attack=True)
        self.outcome(skip=skip, outside=outside, inside=inside)
        self.assertEqual(skip['original_area'], outside['original_area'])
        self.assertEqual(skip['original_area'], inside['original_area'])
        self.assertEqual((skip['in_original_area'], skip['edge_hp'], skip['large_hp']), (True, 9.5, 9.5))
        self.assertEqual((outside['in_original_area'], outside['edge_hp'], outside['large_hp']), (False, 10, 9.5))
        self.assertEqual((inside['in_original_area'], inside['edge_hp'], inside['large_hp']),
                         (True, 9, 9))

