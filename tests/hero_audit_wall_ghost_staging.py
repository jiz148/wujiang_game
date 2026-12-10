
"""R153 browser staging for Pierce and the twelve individually selected walls."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_wall_ghost_maze import WallGhostMazeAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WallGhostStaging(WallGhostMazeAudit):
    def native_pierce_and_twelve_walls_replay_authoritatively(self):
        wall_ghost = create_hero('excel_r153', 1)
        near, far, edge = (create_hero('bard', 2) for _ in range(3))
        board = self.make_board([(wall_ghost, 1, 5), (near, 2, 5), (far, 3, 5), (edge, 0, 5)],
                                (wall_ghost, near, far, edge))
        wall_ghost.current_mana = 3
        for enemy in (near, far, edge):
            enemy.current_mana = 0
            enemy.current_hp = 0.125
            enemy.base_stats.defense = 1
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        script = '\n'.join(row.removeprefix('export ') for row in source.decode('utf-8').splitlines()
                           if not row.startswith('import '))

        def stage(code, snapshots):
            action = next(a for a in board.action_snapshot_for(wall_ghost)['actions'] if a['code'] == code)
            view = quickjs.Context()
            view.eval('const state = {selectedActionCode:' + json.dumps(code) + ', stagedPayload:null}; const action = '
                      + json.dumps(action) + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                      'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                      'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey)); '
                      'const unitById = id => ({id, statuses:[]}); const targetIdsToSet = ids => new Set(ids);')
            view.eval(script)
            results = []
            for cells, should_complete in snapshots:
                view.eval('setStagedPatternCells(' + json.dumps([cell.to_dict() for cell in cells]) + ');')
                chosen, highlighted = json.loads(view.eval(
                    'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys]])'))
                ready = view.eval('canCompleteTargetSelection()')
                self.assertCountEqual(highlighted, [f'{cell.x},{cell.y}' for cell in cells])
                self.assertEqual(ready, should_complete)
                results.append(dict(chosen=chosen, highlighted=highlighted, ready=ready))
            return results

        pierced = stage('pierce', [([near.position], False), ([near.position, far.position], True),
                                  ([edge.position], True)])
        for index, recipients in ((1, [near.unit_id, far.unit_id]), (2, [edge.unit_id])):
            cast = dict(type='skill', unit_id=wall_ghost.unit_id, skill_code='pierce', cells=pierced[index]['chosen'])
            self.assertCountEqual(board.build_queued_action(cast).target_unit_ids, recipients)
            board.perform_action(cast)
            self.settle(board)
            self.assertTrue(all(unit_id not in board.units for unit_id in recipients))
        self.assertEqual(wall_ghost.current_mana, 0)

        # The caster is near the left edge, so keep every one of the twelve
        # selections within the clipped 17×17 range.
        walls = [core.Position(x, y) for y in (1, 2) for x in range(6)]
        maze_stages = stage('wall_ghost_maze', [(walls[:-1], False), (walls, True)])
        cast = dict(type='skill', unit_id=wall_ghost.unit_id, skill_code='wall_ghost_maze',
                    cells=maze_stages[-1]['chosen'])
        board.perform_action(cast)
        self.settle(board)
        self.assertEqual({wall.position for wall in self.walls(board, wall_ghost)}, set(walls))
        self.assertEqual(wall_ghost.current_mana, 0)
        atomic_json(Path('outcome.json'), dict(targeting_sha256=sha256(source).hexdigest(),
                    pierce=pierced, maze=maze_stages, walls=len(walls)))

