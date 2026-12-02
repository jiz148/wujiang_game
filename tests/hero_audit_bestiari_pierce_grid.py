"""R195's native Pierce, from actual targeting stages to paid settlement."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_bestiari_common import BestiariCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BestiariPierceGridAudit(BestiariCommonAudit):
    def native_pierce_stages_clicks_and_settles_legal_grid_patterns(self):
        owner = create_hero('excel_r195', 1)
        near, far, shielded = (create_hero('bard', 2) for _ in range(3))
        board = self.make_board([(owner, 1, 5), (near, 2, 6), (far, 3, 7), (shielded, 0, 5)], (owner, shielded))
        for unit in (near, far, shielded):
            unit.current_mana, unit.base_stats.defense, unit.dodge_charges = 0, 3, 0
        near.current_hp = far.current_hp = 0.25
        shielded.current_hp, shielded.max_health, shielded.shields = 4, 4, 1
        owner.current_mana = 3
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
            ('first_click', near.position, ['2,6'], False),
            ('second_click', far.position, ['2,6', '3,7'], True),
            ('clipped_edge', shielded.position, ['0,5'], True),
        )
        observations = dict(targeting_sha256=sha256(source).hexdigest(), stages={}, rejected=[], settled=[])
        for label, cell, expected, complete in stages:
            if label == 'clipped_edge':
                view.eval('setStagedPatternCells([]);')
            view.eval('setStagedPatternCells([...stagedPatternCells(action), ' + json.dumps(cell.to_dict()) + ']);')
            highlighted, cells = json.loads(view.eval(
                'JSON.stringify([[...currentPreview().secondaryCellKeys], stagedPatternCells(action)])'))
            can_complete = view.eval('canCompleteTargetSelection()')
            observations['stages'][label] = dict(highlighted=highlighted, cells=cells, can_complete=can_complete)
            atomic_json(Path('outcome.json'), observations)
            self.assertCountEqual(highlighted, expected)
            self.assertEqual(can_complete, complete)

        diagonal = self.skill(owner, skill.code, cells=observations['stages']['second_click']['cells'])
        clipped = self.skill(owner, skill.code, cells=observations['stages']['clipped_edge']['cells'])
        unit_only = self.skill(owner, skill.code, target_unit_id=near.unit_id)
        first_click = self.skill(owner, skill.code, cells=observations['stages']['first_click']['cells'])
        for mana, invalid in ((1, diagonal), (3, unit_only), (3, first_click)):
            owner.current_mana = mana
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
            self.assertEqual((owner.current_mana, skill.uses_this_turn, near.current_hp, far.current_hp),
                             (mana, 0, 0.25, 0.25))
            observations['rejected'].append(dict(action=invalid, mana=mana))

        for cast, victims, mana, uses, shields in (
            (diagonal, (near, far), 1.5, 1, 1), (clipped, (shielded,), 0, 2, 0),
        ):
            declared = board.build_queued_action(cast)
            self.assertCountEqual(declared.target_unit_ids, [unit.unit_id for unit in victims])
            self.assertCountEqual(declared.target_cells, [core.Position(**cell) for cell in cast['cells']])
            self.play(board, cast)
            self.assertTrue(all(unit.unit_id not in board.units for unit in (near, far)))
            self.assertEqual((owner.current_mana, skill.uses_this_turn, shielded.current_hp, shielded.total_shields()),
                             (mana, uses, 4, shields))
            observations['settled'].append(dict(action=cast, recipients=declared.target_unit_ids, mana=mana,
                                                uses=uses, shielded_hp=shielded.current_hp,
                                                shielded_shields=shielded.total_shields()))
            atomic_json(Path('outcome.json'), observations)
