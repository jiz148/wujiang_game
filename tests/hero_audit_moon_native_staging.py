"""Native R069 Machine Gun and Flash cell selection matches official settlement."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_moon_beast_common import MoonBeastCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MoonNativeStaging(MoonBeastCommonAudit):
    def native_gun_and_flash_confirm_the_same_cells_the_server_settles(self):
        owner = create_hero('excel_r069', 1)
        line = [create_hero('bard', 2) for _ in range(3)]
        edge, distant_flash = (create_hero('bard', 2) for _ in range(2))
        gun_positions = [(2, 5), (3, 5), (4, 5)]
        board = self.make_board([(owner, 1, 5), (edge, 0, 5), (distant_flash, 0, 0),
                                 *((unit, x, y) for unit, (x, y) in zip(line, gun_positions))],
                                (owner, *line, edge, distant_flash))
        for enemy in (*line, edge):
            enemy.current_hp, enemy.base_stats.defense = 0.25, 1
            enemy.current_mana = 0
        distant_flash.current_mana = 0
        before_hp = distant_flash.current_hp
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        script = '\n'.join(row.removeprefix('export ') for row in source.decode('utf-8').splitlines()
                           if not row.startswith('import '))
        saved = {}
        clicks = {
            'machine_gun': [
                ('first', [(2, 5)], False),
                ('second', [(2, 5), (3, 5)], False),
                ('third', gun_positions, True),
                ('edge', [(0, 5)], True),
            ],
            'moon_flash': [
                ('first', [(0, 1)], False),
                ('second', [(0, 1), (1, 1)], False),
                ('third', [(0, 1), (1, 1), (0, 0)], False),
                ('fourth', [(0, 1), (1, 1), (0, 0), (1, 0)], True),
            ],
        }

        def stage(code):
            action = next(item for item in board.action_snapshot_for(owner)['actions'] if item['code'] == code)
            self.assertEqual(action['preview']['selection']['mode'], 'pattern_cells')
            view = quickjs.Context()
            view.eval('const state = {selectedActionCode:' + json.dumps(code) + ', stagedPayload:null}; const action = '
                      + json.dumps(action) + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                      'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                      'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey)); '
                      'const unitById = id => ({id, statuses:[]}); const targetIdsToSet = ids => new Set(ids);')
            view.eval(script)
            saved[code] = {}
            for label, cells, ready in clicks[code]:
                payload = self.cells(*cells)
                view.eval('setStagedPatternCells(' + json.dumps(payload) + ');')
                chosen, highlighted = json.loads(view.eval(
                    'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys]])'))
                complete = view.eval('canCompleteTargetSelection()')
                self.assertCountEqual(chosen, payload)
                self.assertCountEqual(highlighted, [f'{x},{y}' for x, y in cells])
                self.assertEqual(complete, ready)
                saved[code][label] = dict(cells=chosen, highlighted=highlighted, ready=complete)

        stage('machine_gun')
        gun = self.skill(owner, 'machine_gun', cells=saved['machine_gun']['third']['cells'])
        self.assertCountEqual(board.build_queued_action(gun).target_unit_ids, [unit.unit_id for unit in line])
        self.play(board, gun)
        self.assertTrue(all(unit.unit_id not in board.units for unit in line))
        self.advance(board, owner)
        edge_cast = self.skill(owner, 'machine_gun', cells=saved['machine_gun']['edge']['cells'])
        self.play(board, edge_cast)
        self.assertNotIn(edge.unit_id, board.units)

        stage('moon_flash')
        flash = self.skill(owner, 'moon_flash', cells=saved['moon_flash']['fourth']['cells'])
        self.assertEqual(board.build_queued_action(flash).target_unit_ids, [distant_flash.unit_id])
        self.play(board, flash)
        self.assertTrue(distant_flash.has_status('闪光弹'))
        self.assertEqual(distant_flash.current_hp, before_hp)
        atomic_json(Path('outcome.json'), dict(targeting_sha256=sha256(source).hexdigest(), stages=saved,
                    confirmed_gun=[unit.unit_id for unit in line], confirmed_edge=edge.unit_id,
                    flash_recipient=distant_flash.unit_id, flash_hp=before_hp,
                    source_mana=owner.current_mana))

