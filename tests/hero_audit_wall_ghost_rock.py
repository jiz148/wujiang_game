"""R153 ordinary movement across a special-terrain board cell.

R180 shares the terrain traits but its source does not explicitly prohibit
stopping on terrain. This R153 test makes no claim about R180's legal landing.
"""

from pathlib import Path
import time

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WallGhostRockAudit(GreatGodAudit):
    def rock_board(self):
        ghost, enemy = create_hero('excel_r153', 1), create_hero('bard', 2)
        board = self.make_board([(ghost, 7, 7), (enemy, 12, 7)], (ghost, enemy))
        board.special_terrain_cells.add((8, 7))
        self.assertNotIn((8, 7), board.blocked_cells)
        self.assertFalse(board.units_at(core.Position(8, 7)))
        return board, ghost

    def ordinary_move_crosses_rock_and_cannot_end_on_it(self):
        landing_board, landing_ghost = self.rock_board()
        stop = dict(type='move', unit_id=landing_ghost.unit_id, path=[dict(x=8, y=7)])
        try:
            landing_board.perform_action(stop)
            self.settle(landing_board)
        except core.ActionError as exc:
            rejection = str(exc)
        else:
            rejection = None

        board, ghost = self.rock_board()
        cross = dict(type='move', unit_id=ghost.unit_id, path=[dict(x=8, y=7), dict(x=9, y=7)])
        wall, cpu = time.perf_counter(), time.process_time()
        board.perform_action(cross)
        self.settle(board)
        elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        atomic_json(Path('outcome.json'), dict(
            landing=dict(action=stop, rejection=rejection, position=landing_ghost.position.to_dict()),
            crossing=dict(action=cross, position=ghost.position.to_dict(), moves_used=ghost.normal_move_actions_used,
                          steps_used=ghost.normal_move_steps_used, move_used=ghost.move_used),
            scope='R153 原文明确不得在地形停留。R180 仅写移动穿越地形，落点不在本例范围内。'))
        self.assertEqual((bool(rejection), landing_ghost.position), (True, core.Position(7, 7)))
        self.assertEqual((ghost.position, ghost.normal_move_actions_used, ghost.normal_move_steps_used, ghost.move_used),
                         (core.Position(9, 7), 0, 0, False))
        followup = dict(type='move', unit_id=ghost.unit_id, path=[dict(x=10, y=7)])
        board.perform_action(followup)
        self.settle(board)
        self.assertEqual((ghost.position, ghost.normal_move_actions_used), (core.Position(10, 7), 1))
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
            samples_wall_cpu_ms=[elapsed], verified_components=['WallGhostTerrainTrait', 'WallGhostResetTrait'],
            selection='普通移动穿过特殊地形格，实际再次移动', action=cross, followup=followup))
