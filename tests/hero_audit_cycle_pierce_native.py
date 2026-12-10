"""Native R198 Pierce in the staged client and official battle."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_cycle_rules import CycleRuleTests
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class CyclePierceNative(CycleRuleTests):
    def test_native_pierce_stages_full_line_and_settles_clipped_edge(self):
        rider = create_hero('excel_r198', 1)
        near, far, edge, outside = [create_hero('bard', 2) for _ in range(4)]
        battle = self.make_board([(rider, 1, 5), (near, 2, 5), (far, 3, 5),
                                  (edge, 0, 5), (outside, 4, 6)], (rider, outside))
        rider.current_mana = 3
        for enemy in (near, far, edge, outside):
            enemy.current_hp = enemy.max_health = 4
            enemy.base_stats.defense = 2
            enemy.current_mana = 0

        action = next(action for action in battle.action_snapshot_for(rider)['actions']
                      if action['code'] == 'pierce')
        targeting = (Path(__file__).resolve().parents[1] / 'static/tactical/targeting.js').read_bytes()
        view = quickjs.Context()
        view.eval('const state = {selectedActionCode:"pierce", stagedPayload:null}; const action = '
                  + json.dumps(action) + '; const hoveredAction = () => action; const selectedAction = hoveredAction; '
                  'const canInteract = () => true; const isGameOver = () => false; const isRespawnMode = () => false; '
                  'const positionKey = p => p.x + "," + p.y; const positionsToSet = cells => new Set(cells.map(positionKey));')
        view.eval('\n'.join(line.removeprefix('export ') for line in targeting.decode('utf-8').splitlines()
                            if not line.startswith('import ')))

        def stage(cells, ready):
            view.eval('setStagedPatternCells(' + json.dumps(cells) + ');')
            staged, highlight, complete = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(action), [...currentPreview().secondaryCellKeys], '
                'canCompleteTargetSelection()])'))
            self.assertEqual(staged, cells)
            self.assertCountEqual(highlight, [f'{cell["x"]},{cell["y"]}' for cell in cells])
            self.assertEqual(complete, ready)
            return dict(cells=staged, highlights=highlight, ready=complete)

        def cast(staged):
            return dict(type='skill', unit_id=rider.unit_id, skill_code='pierce', cells=staged['cells'])

        first = stage([near.position.to_dict()], False)
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast(first))
        self.assertEqual((rider.current_mana, rider.get_skill('pierce').uses_this_turn), (3, 0))

        full = stage([near.position.to_dict(), far.position.to_dict()], True)
        full_action = cast(full)
        self.assertCountEqual(battle.build_queued_action(full_action).target_unit_ids, (near.unit_id, far.unit_id))
        self.play(battle, full_action)
        self.assertEqual((near.current_hp, far.current_hp, edge.current_hp, outside.current_hp, rider.current_mana),
                         (3, 3, 4, 4, 1.5))

        clipped = stage([edge.position.to_dict()], True)
        edge_action = cast(clipped)
        self.assertEqual(battle.build_queued_action(edge_action).target_unit_ids, [edge.unit_id])
        self.play(battle, edge_action)
        self.assertEqual((edge.current_hp, outside.current_hp, rider.current_mana,
                          rider.attacks_used, rider.normal_move_actions_per_turn()), (3, 4, 0, 0, 1))
        atomic_json(Path('outcome.json'), dict(targeting_sha256=sha256(targeting).hexdigest(),
                    incomplete=first, full=full, clipped=clipped, full_action=full_action,
                    edge_action=edge_action, edge_remaining_hp=edge.current_hp))
