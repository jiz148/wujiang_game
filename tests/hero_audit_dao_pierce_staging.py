"""Native Dao Pierce stages the same cells the authority settles."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_dao_common import DaoCommonAudit
from wujiang.tools.ai_stress import atomic_json


class DaoPierceStaging(DaoCommonAudit):
    def native_pierce_clicks_preserve_highlight_and_settle_selected_cells(self):
        board, dao, (near, far, edge, _), _ = self.pierce_board()
        dao.current_mana = 3
        action = next(entry for entry in board.action_snapshot_for(dao)['actions'] if entry['code'] == 'pierce')
        self.assertEqual(action['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = ' + json.dumps(action)
                  + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        stages = {}
        for label, cells, highlights, can_complete in (
            ('interior_first', [near.position], ['2,5'], False),
            ('interior_second', [near.position, far.position], ['2,5', '3,5'], True),
            ('edge', [edge.position], ['0,5'], True),
        ):
            view.eval('setStagedPatternCells(' + json.dumps([cell.to_dict() for cell in cells]) + ');')
            chosen, highlighted = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys]])'))
            ready = view.eval('canCompleteTargetSelection()')
            stages[label] = dict(cells=chosen, highlighted=highlighted, ready=ready)
            self.assertCountEqual(highlighted, highlights)
            self.assertEqual(ready, can_complete)

        cast = dict(type='skill', unit_id=dao.unit_id, skill_code='pierce', cells=stages['interior_second']['cells'])
        declared = board.build_queued_action(cast)
        self.assertCountEqual(declared.target_unit_ids, [near.unit_id, far.unit_id])
        self.use(board, cast)
        self.assertEqual(dao.current_mana, 1.5)
        self.assertTrue(all(unit.unit_id not in board.units for unit in (near, far)))
        atomic_json(Path('outcome.json'), dict(targeting_sha256=sha256(source).hexdigest(),
                    stages=stages, defeated=declared.target_unit_ids, mana=dao.current_mana))
