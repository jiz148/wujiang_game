"""R209 real staged Pierce targeting and ordinary single-cell edge execution."""

import json
from pathlib import Path

import quickjs

from hero_audit_ed_native_edges import EdNativeEdges
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.heroes.registry import create_hero


class KotaroPierceTargeting(EdNativeEdges):
    def real_pierce_highlights_each_selected_cell_and_accepts_a_clipped_board_edge(self):
        owner, near, far, edge = (create_hero(code, side) for code, side in (
            ('excel_r209', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.arena([(owner, (1, 5)), (near, (2, 5)), (far, (3, 5)), (edge, (0, 5))],
                           (owner, near, far, edge))
        owner.current_mana = 4
        for target in (near, far, edge):
            target.current_hp = target.max_health = 4
            target.base_stats.defense, target.current_mana = 2, 0
        entry = board.skill_action_entry(owner, owner.get_skill('pierce'))
        script = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_text(encoding='utf-8')
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = '
                  + json.dumps(entry) + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                  'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                  'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in script.splitlines() if not line.startswith('import ')))

        def stage(units, ready):
            cells = [unit.position.to_dict() for unit in units]
            view.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            highlights, complete = json.loads(view.eval(
                'JSON.stringify([[...currentPreview().secondaryCellKeys], canCompleteTargetSelection()])'))
            self.assertEqual(complete, ready)
            self.assertCountEqual(highlights, [f'{cell["x"]},{cell["y"]}' for cell in cells])
            return self.skill(owner, 'pierce', cells=cells), highlights

        incomplete, one = stage([near], False)
        with self.assertRaises(ActionError):
            self.play(board, incomplete)
        full, two = stage([near, far], True)
        self.play(board, full)
        self.assertEqual((near.current_hp, far.current_hp, edge.current_hp, owner.current_mana), (3, 3, 4, 2.5))
        clipped, border = stage([edge], True)
        self.play(board, clipped)
        self.assertEqual((near.current_hp, far.current_hp, edge.current_hp, owner.current_mana), (3, 3, 3, 1))
        self.outcome(first_cell_highlights=one, full_pattern_highlights=two, clipped_edge_highlights=border,
                     real_hp=[near.current_hp, far.current_hp, edge.current_hp], edge_uses_one_cell=True)
