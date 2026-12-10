"""R207 Pierce uses the staged client selection and frozen board geometry."""

import json
from pathlib import Path

import quickjs

from hero_audit_kamp_native_edges import KampNativeEdges
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero


class KampPierceTargeting(KampNativeEdges):
    def native_pierce_stages_each_cell_and_resolves_the_complete_or_clipped_line(self):
        kamp, near, far, edge, witness = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.arena([(kamp, (1, 5)), (near, (2, 5)), (far, (3, 5)), (edge, (0, 5)),
                            (witness, (5, 5))], (kamp, near, far, edge, witness))
        self.healthy((kamp, near, far, edge, witness))
        kamp.current_mana = 5
        near.shields = 1
        action = next(action for action in board.action_snapshot_for(kamp)['actions'] if action['code'] == 'pierce')
        script = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_text(encoding='utf-8')
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = '
                  + json.dumps(action) + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                  'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                  'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in script.splitlines() if not line.startswith('import ')))

        def stage(units, ready):
            cells = [unit.position.to_dict() for unit in units]
            view.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            staged, highlight, complete = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys], '
                'canCompleteTargetSelection()])'))
            self.assertEqual((staged, complete), (cells, ready))
            self.assertCountEqual(highlight, [f'{cell["x"]},{cell["y"]}' for cell in cells])
            return self.skill(kamp, 'pierce', cells=staged), highlight

        incomplete, first_highlights = stage([near], False)
        with self.assertRaises(ActionError):
            board.perform_action(incomplete)
        self.assertEqual(kamp.current_mana, 5)
        full, full_highlights = stage([near, far], True)
        self.assertCountEqual(board.build_queued_action(full).target_unit_ids, (near.unit_id, far.unit_id))
        self.play(board, full)
        self.assertEqual((near.total_shields(), near.current_hp, far.current_hp, edge.current_hp, witness.current_hp),
                         (0, 15, 14, 15, 16))
        clipped, edge_highlights = stage([edge], True)
        self.assertEqual(board.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
        self.play(board, clipped)
        self.assertEqual((kamp.current_mana, near.current_hp, far.current_hp, edge.current_hp, witness.current_hp),
                         (2, 14, 13, 13, 16))
        with self.assertRaises(ActionError):
            board.perform_action(full)
        self.assertEqual((kamp.current_mana, kamp.get_skill('pierce').uses_this_turn), (2, 2))
        self.outcome(incomplete_highlights=first_highlights, full_highlights=full_highlights,
                     edge_highlights=edge_highlights, shield_caught_first_damage=True, paid_casts=2,
                     third_rejected=True, outside_hp=witness.current_hp)
