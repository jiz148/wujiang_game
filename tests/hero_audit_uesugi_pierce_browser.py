"""The R215 native two-cell Pierce uses the current production staged input."""
import json
from pathlib import Path

import quickjs

from hero_audit_lucun_wall_choices import LucunChoices, core, create_hero


class UesugiPierceBrowser(LucunChoices):
    def staged_pierce_retains_the_first_highlight_and_settles_full_and_clipped_areas(self):
        owner, near, far, edge = (create_hero(code, side) for code, side in (
            ('excel_r215', 1), ('bard', 2), ('bard', 2), ('bard', 2)))
        battle = self.board([(owner, 1, 5), (near, 2, 5), (far, 3, 5), (edge, 0, 5)],
                            (owner, near, far, edge), total=4)
        for unit in (near, far, edge):
            unit.current_hp, unit.max_health, unit.current_mana, unit.base_stats.defense = 8, 8, 0, 4
        action = battle.skill_action_entry(owner, owner.get_skill('pierce'))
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
            staged, highlights, complete = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys], '
                'canCompleteTargetSelection()])'))
            self.assertEqual((staged, complete), (cells, ready))
            self.assertCountEqual(highlights, [f'{cell["x"]},{cell["y"]}' for cell in cells])
            return self.skill(owner, 'pierce', cells=staged), highlights

        incomplete, first = stage([near], False)
        with self.assertRaises(core.ActionError):
            battle.perform_action(incomplete)
        self.assertEqual((owner.current_mana, near.current_hp), (5, 8))
        full, both = stage([near, far], True)
        self.assertCountEqual(battle.build_queued_action(full).target_unit_ids, [near.unit_id, far.unit_id])
        self.play(battle, full)
        self.assertEqual((owner.current_mana, near.current_hp, far.current_hp, edge.current_hp),
                         (3.5, 7.5, 7.5, 8))
        clipped, border = stage([edge], True)
        self.assertEqual(battle.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
        self.play(battle, clipped)
        self.assertEqual((owner.current_mana, edge.current_hp), (2, 7.5))
        self.evidence(first_highlight=first, both_highlights=both, clipped_highlight=border,
                      true_full_hits=[near.current_hp, far.current_hp], true_edge_hit=edge.current_hp)
