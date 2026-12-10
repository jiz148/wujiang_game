"""R165 production board clicks and settlement for native Remote Dragon Breath."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MirrorBreathStaging(MirrorCommonAudit):
    def native_breath_selects_interior_and_clipped_edge_cells(self):
        mage = create_hero('excel_r165', 1)
        first, second, outside, edge = (create_hero('elite_soldier', 2) for _ in range(4))
        battle = self.make_board([(mage, 4, 5), (first, 8, 5), (second, 9, 6),
                                  (outside, 10, 6), (edge, 0, 6)], (mage, outside))
        first.current_hp = second.current_hp = outside.current_hp = 0.25
        for victim in (first, second, edge):
            victim.current_mana = 0
        edge.shields = 1
        edge_hp = edge.current_hp
        mage.current_mana = 4
        snapshot = next(action for action in battle.action_snapshot_for(mage)['actions']
                        if action['code'] == 'remote_dragon_breath')
        self.assertGreater(battle.distance_between_units(mage, second), mage.targeting_range())
        self.assertEqual(snapshot['preview']['selection']['mode'], 'pattern_cells')

        root = Path(__file__).resolve().parents[1] / 'static'
        scripts = {name: (root / name).read_text(encoding='utf8') for name in (
            'tactical/targeting.js', 'tactical/board-input.js', 'core/events.js',
        )}
        view = quickjs.Context()
        view.eval('const action = ' + json.dumps(snapshot) + '; const state = '
                  + json.dumps(dict(selectedActionCode=snapshot['code'], selectedUnitId=mage.unit_id,
                                    stagedPayload=None)) + ';')
        view.eval('''
            const submitted = [];
            const hoveredAction = () => action;
            const selectedAction = hoveredAction;
            const canInteract = () => true;
            const isGameOver = () => false;
            const isRespawnMode = () => false;
            const isDamageChoiceMode = () => false;
            const isChainMode = () => false;
            const unitById = () => null;
            const inspectBoardUnit = () => {};
            const render = () => {};
            const positionKey = point => point.x + ',' + point.y;
            const positionsToSet = cells => new Set(cells.map(positionKey));
            const performAction = payload => submitted.push(payload);
        ''')
        for script in ('tactical/targeting.js', 'tactical/board-input.js'):
            view.eval('\n'.join(line.removeprefix('export ') for line in scripts[script].splitlines()
                                if not line.startswith('import ')))
        # Register only this existing DOM callback and capture its emitted action.
        registration = '  $("complete-targeting").addEventListener("click", '
        _, found, rest = scripts['core/events.js'].partition(registration)
        self.assertTrue(found)
        handler, end, _ = rest.partition('\n  });')
        self.assertTrue(end)
        view.eval(f'const confirmTarget = {handler}\n  }};')

        def click(x, y, occupant=None):
            token = None if occupant is None else {'id': occupant.unit_id}
            view.eval(f'onBoardClick({x}, {y}, {json.dumps(token)});')

        def stage(expected, ready):
            result = json.loads(view.eval('JSON.stringify({ cells: stagedPatternCells(), '
                                         'highlighted: [...currentPreview().secondaryCellKeys], '
                                         'ready: canCompleteTargetSelection() })'))
            self.assertCountEqual(result['cells'], [dict(x=x, y=y) for x, y in expected])
            self.assertCountEqual(result['highlighted'], [f'{x},{y}' for x, y in expected])
            self.assertEqual(result['ready'], ready)
            return result

        interior, interior_steps = [], []
        for x, y, victim in ((8, 5, first), (8, 6, None), (9, 5, None), (9, 6, second)):
            click(x, y, victim)
            interior.append((x, y))
            interior_steps.append(stage(interior, len(interior) == 4))
            if len(interior) == 1:
                click(11, 7)
                stage(interior, False)
                view.eval('confirmTarget()')
                self.assertEqual(view.eval('submitted.length'), 0)
        view.eval('confirmTarget(); state.stagedPayload = null;')

        click(0, 5)
        edge_steps = [stage([(0, 5)], False)]
        click(0, 6, edge)
        edge_steps.append(stage([(0, 5), (0, 6)], True))
        view.eval('confirmTarget()')
        casts = json.loads(view.eval('JSON.stringify(submitted)'))
        self.assertEqual(len(casts), 2)
        self.assertEqual([cast['skill_code'] for cast in casts], ['remote_dragon_breath'] * 2)

        interior_receipt = battle.build_queued_action(casts[0])
        self.assertCountEqual(interior_receipt.target_unit_ids, [first.unit_id, second.unit_id])
        self.play(battle, casts[0])
        self.assertNotIn(first.unit_id, battle.units)
        self.assertNotIn(second.unit_id, battle.units)
        self.assertEqual((outside.current_hp, mage.current_mana), (0.25, 2))

        edge_receipt = battle.build_queued_action(casts[1])
        self.assertEqual(edge_receipt.target_unit_ids, [edge.unit_id])
        self.play(battle, casts[1])
        self.assertEqual((edge.current_hp, edge.total_shields(), mage.current_mana), (edge_hp, 0, 0))
        self.assertEqual(mage.get_skill('remote_dragon_breath').uses_this_turn, 2)
        atomic_json(Path('outcome.json'), dict(casts=casts, interior=interior_steps, edge=edge_steps,
                    defeated=interior_receipt.target_unit_ids, edge_hp=edge.current_hp, remaining_mana=mage.current_mana,
                    scripts={name: sha256((root / name).read_bytes()).hexdigest() for name in scripts}))
