"""R194's native Pierce pattern selection and formal settlement."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AlexanderPierceGridAudit(MirrorCommonAudit):
    def native_pierce_stages_clicks_and_settles_legal_grid_patterns(self):
        owner = create_hero('excel_r194', 1)
        first, second, clipped, bystander = (create_hero('bard', 2) for _ in range(4))
        board = self.make_board([(owner, 1, 5), (first, 2, 6), (second, 3, 7), (clipped, 0, 5), (bystander, 2, 5)],
                                (owner, first, second, clipped, bystander))
        owner.current_mana = 3
        enemies = (first, second, clipped, bystander)
        for unit in enemies:
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 4
        skill = owner.get_skill('pierce')
        action = next(entry for entry in board.action_snapshot_for(owner)['actions'] if entry['code'] == skill.code)
        self.assertEqual(action['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = ' + json.dumps(action)
                  + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                    'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                    'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))

        stages = (
            ('diagonal_first', first.position, ['2,6'], '3,7', False),
            ('diagonal_second', second.position, ['2,6', '3,7'], None, True),
            ('clipped_edge', clipped.position, ['0,5'], None, True),
        )
        observations = dict(targeting_sha256=sha256(source).hexdigest(), stages={}, rejected=[], settled=[])
        for name, cell, expected, next_cell, complete in stages:
            if name == 'clipped_edge':
                view.eval('setStagedPatternCells([]);')
            view.eval('setStagedPatternCells([...stagedPatternCells(action), ' + json.dumps(cell.to_dict()) + ']);')
            chosen, available, payload = json.loads(view.eval('JSON.stringify([[...currentPreview().secondaryCellKeys], '
                '[...currentPreview().cellKeys], stagedPatternCells(action)])'))
            can_complete = view.eval('canCompleteTargetSelection()')
            observations['stages'][name] = dict(chosen=chosen, available=available, cells=payload,
                                                 can_complete=can_complete)
            atomic_json(Path('outcome.json'), observations)
            self.assertCountEqual(chosen, expected)
            if next_cell is not None:
                self.assertIn(next_cell, available)
            self.assertEqual(can_complete, complete)

        invalid_payloads = (
            dict(target_unit_id=first.unit_id),
            dict(cells=observations['stages']['diagonal_first']['cells']),
            dict(cells=[dict(x=2, y=6), dict(x=1, y=4)]),
            dict(cells=[dict(x=2, y=6), dict(x=2, y=4)]),
        )
        for payload in invalid_payloads:
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(owner, skill.code, **payload))
            self.assertEqual((owner.current_mana, skill.uses_this_turn), (3, 0))
            self.assertEqual([unit.current_hp for unit in enemies], [0.25] * len(enemies))
            observations['rejected'].append(payload)
        for name, victims, mana, uses in (('diagonal_second', (first, second), 1.5, 1),
                                           ('clipped_edge', (clipped,), 0, 2)):
            cells = observations['stages'][name]['cells']
            cast = self.skill(owner, skill.code, cells=cells)
            declared = board.build_queued_action(cast)
            self.assertCountEqual(declared.target_cells, [core.Position(**cell) for cell in cells])
            self.assertCountEqual(declared.target_unit_ids, [unit.unit_id for unit in victims])
            self.play(board, cast)
            self.assertTrue(all(unit.unit_id not in board.units for unit in victims))
            self.assertEqual((owner.current_mana, skill.uses_this_turn, bystander.current_hp), (mana, uses, 0.25))
            observations['settled'].append(dict(action=cast, defeated=declared.target_unit_ids, mana=mana, uses=uses))
            atomic_json(Path('outcome.json'), observations)
