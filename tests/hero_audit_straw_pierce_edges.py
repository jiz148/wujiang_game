"""R189 Pierce declaration, targeting, and the actual use clock."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class StrawPierceEdges(MirrorCommonAudit):
    @staticmethod
    def cells(*points):
        return [dict(x=x, y=y) for x, y in points]

    def the_edge_clips_and_the_two_use_clock_preserves_actual_mana(self):
        actor, edge, inside = (create_hero(code, side) for code, side in (
            ('excel_r189', 1), ('elite_soldier', 2), ('elite_soldier', 2)))
        board = self.make_board([(actor, 1, 5), (edge, 0, 5), (inside, 2, 5)], (actor, edge, inside))
        skill = actor.get_skill('pierce')
        actor.current_mana = 4
        for target in (edge, inside):
            target.current_hp, target.current_mana, target.base_stats.defense = 0.25, 0, 1
        inside.shields = 1
        action = next(entry for entry in board.action_snapshot_for(actor)['actions'] if entry['code'] == skill.code)
        self.assertEqual(action['preview']['target_unit_ids'], [])
        source = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null};'
                  + 'const action = ' + json.dumps(action) + ';'
                  + 'const hoveredAction = () => action; const selectedAction = hoveredAction;'
                  + 'const isGameOver = () => false; const isRespawnMode = () => false;'
                  + 'const positionKey = p => p.x + "," + p.y;'
                  + 'const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in source.decode('utf-8').splitlines()
                            if not line.startswith('import ')))
        highlights = []
        for points, expected, complete in ((((2, 5),), ['2,5'], False),
                                           (((2, 5), (3, 5)), ['2,5', '3,5'], True),
                                           (((0, 5),), ['0,5'], True)):
            view.eval('setStagedPatternCells(' + json.dumps(self.cells(*points)) + ');')
            shown = json.loads(view.eval('JSON.stringify([...currentPreview().secondaryCellKeys])'))
            done = view.eval('patternSelectionCanComplete(action)')
            self.assertCountEqual(shown, expected)
            self.assertEqual(done, complete)
            highlights.append(dict(selected=shown, complete=done))
        for invalid in (dict(cells=self.cells((2, 5))), dict(cells=self.cells((3, 5), (4, 5))),
                        dict(cells=self.cells((2, 5), (2, 7))), dict(target_unit_id=inside.unit_id)):
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(actor, skill.code, **invalid))
            self.assertEqual((actor.current_mana, skill.uses_this_turn), (4, 0))
        clipped = self.skill(actor, skill.code, cells=self.cells((0, 5)))
        line = self.skill(actor, skill.code, cells=self.cells((2, 5), (3, 5)))
        self.assertEqual(board.build_queued_action(clipped).target_unit_ids, [edge.unit_id])
        self.assertFalse(board.build_queued_action(line).payload['ignore_shield'])
        self.play(board, clipped)
        self.assertNotIn(edge.unit_id, board.units)
        self.assertEqual((inside.current_hp, actor.current_mana, skill.uses_this_turn), (0.25, 3.5, 1))
        self.play(board, line)
        self.assertEqual((inside.current_hp, inside.total_shields(), actor.current_mana, skill.uses_this_turn),
                         (0.25, 0, 2, 2))
        with self.assertRaises(core.ActionError):
            board.perform_action(line)
        self.assertEqual((inside.current_hp, actor.current_mana, skill.uses_this_turn), (0.25, 2, 2))
        self.advance(board, actor)
        self.assertEqual(skill.uses_this_turn, 0)
        actor.current_mana = 1
        with self.assertRaises(core.ActionError):
            board.perform_action(line)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (1, 0))
        actor.current_mana = 1.5
        self.play(board, line)
        self.assertNotIn(inside.unit_id, board.units)
        self.assertEqual((actor.current_mana, skill.uses_this_turn), (1, 1))
        atomic_json(Path('outcome.json'), dict(highlights=highlights, targeting_sha256=sha256(source).hexdigest(),
                    clipped=clipped, refired=line, final_mana=actor.current_mana))
