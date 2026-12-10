"""Native R157 grid clicks and formal settlement of the browser's staged cells."""

from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import quickjs

from hero_audit_lev_breath_edge import __file__ as project_anchor
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class LevNativeGrids(unittest.TestCase):
    def native_grids_settle_remote_pierce_clipped_breath_and_team_pierce(self):
        board = core.Battle(width=9, height=8)
        lev = create_hero('excel_r157', 1)
        near, beyond, edge, witness = (create_hero('elite_soldier', 2) for _ in range(4))
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047', 'excel_r055')]
        locations = [(lev, 1, 3), (near, 2, 3), (beyond, 3, 3), (edge, 0, 3), (witness, 1, 5),
                     *[(unit, x, 6) for unit, x in zip(swords, (2, 4, 7))]]
        for unit, x, y in locations:
            board.add_unit(unit, core.Position(x, y))
        board.configure_turn_order([lev.unit_id, near.unit_id])
        board.start_battle()
        for target in (near, beyond, edge, witness):
            target.max_health = target.current_hp = 8
            target.base_stats.defense = 1
            target.current_mana = 0
        lev.current_mana = 3.5
        self.assertEqual(lev.targeting_range(), 1)
        team_code = 'chess_synergy_pierce'
        self.assertNotIn(team_code, lev.skill_map())
        tags = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute) for unit in swords}
        bonuses = synergy_counts([SimpleNamespace(code=unit.hero_code) for unit in swords], tags)
        bond = next(entry for entry in bonuses if (entry['category'], entry['name']) == ('role', '剑士'))
        self.assertEqual(bond['tier'], 1)
        field = SynergyField({1: [bond]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertIn(team_code, lev.skill_map())
        self.assertNotIn(team_code, near.skill_map())
        self.assertEqual(lev.targeting_range(), 1)

        view, fingerprints = self.native_browser()
        observations = dict(native_source_sha256=fingerprints, stages={}, settlements={})

        def select(code):
            entry = next(item for item in board.action_snapshot_for(lev)['actions'] if item['code'] == code)
            self.assertTrue(entry['available'])
            self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
            view.eval('selectAction(' + json.dumps(entry) + ')')

        def click(label, position, highlights, *, ready, target=None):
            args = [*position, {'id': target.unit_id} if target is not None else None]
            view.eval('onBoardClick(...' + json.dumps(args) + ')')
            staged, shown, selectable, complete = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(), [...currentPreview().secondaryCellKeys], '
                '[...currentPreview().cellKeys], canCompleteTargetSelection()])'))
            observations['stages'][label] = dict(cells=staged, highlighted=shown, selectable_cells=selectable,
                                                  can_complete=complete)
            self.assertCountEqual(shown, highlights)
            self.assertEqual(complete, ready)
            return staged, selectable

        def cast(code, cells):
            return dict(type='skill', unit_id=lev.unit_id, skill_code=code, cells=cells)

        def settle(code, cells, recipients, *, mana):
            payload = cast(code, cells)
            declared = board.build_queued_action(payload)
            self.assertCountEqual(declared.target_cells, [core.Position(**cell) for cell in cells])
            self.assertCountEqual(declared.target_unit_ids, [unit.unit_id for unit in recipients])
            self.assertEqual(view.eval('unconfirmedSubmissions'), 0)
            board.perform_action(payload)
            for _ in range(8):
                if board.pending_chain is None:
                    break
                board.perform_action({'type': 'chain_skip'})
            self.assertIsNone(board.pending_chain)
            self.assertEqual(lev.current_mana, mana)
            observations['settlements'][code] = dict(payload=payload, mana=mana,
                                                     recipients=declared.target_unit_ids)

        select('remote_pierce')
        _, selectable = click('pierce-first', (2, 3), ['2,3'], ready=False, target=near)
        self.assertIn('3,3', selectable)
        self.assertNotIn('4,3', selectable)
        click('pierce-ignored-gap', (4, 3), ['2,3'], ready=False)
        line, _ = click('pierce-second', (3, 3), ['2,3', '3,3'], ready=True, target=beyond)
        self.assertEqual([board.unit_distance_to_cell(lev, core.Position(**cell)) for cell in line], [1, 2])
        with self.assertRaises(core.ActionError):
            board.perform_action(cast('remote_pierce', [dict(x=3, y=3), dict(x=4, y=3)]))
        self.assertEqual(lev.current_mana, 3.5)
        settle('remote_pierce', line, (near, beyond), mana=2)
        self.assertEqual((near.current_hp, beyond.current_hp, edge.current_hp, witness.current_hp), (7, 7, 8, 8))

        select('remote_dragon_breath')
        click('breath-interior-first', (2, 3), ['2,3'], ready=False, target=near)
        incomplete, _ = click('breath-interior-half', (2, 4), ['2,3', '2,4'], ready=False)
        with self.assertRaises(core.ActionError):
            board.perform_action(cast('remote_dragon_breath', incomplete))
        self.assertEqual((lev.current_mana, edge.current_hp), (2, 8))
        click('breath-remove-second', (2, 4), ['2,3'], ready=False)
        click('breath-remove-first', (2, 3), [], ready=False, target=near)
        _, selectable = click('breath-clipped-first', (0, 3), ['0,3'], ready=False, target=edge)
        self.assertIn('0,4', selectable)
        clipped, _ = click('breath-clipped-second', (0, 4), ['0,3', '0,4'], ready=True)
        settle('remote_dragon_breath', clipped, (edge,), mana=0)
        self.assertEqual((near.current_hp, beyond.current_hp, edge.current_hp, witness.current_hp), (7, 7, 7, 8))

        select(team_code)
        short, _ = click('free-pierce-clipped', (0, 3), ['0,3'], ready=True, target=edge)
        settle(team_code, short, (edge,), mana=0)
        self.assertEqual((near.current_hp, beyond.current_hp, edge.current_hp, witness.current_hp), (7, 7, 6, 8))
        self.assertEqual(tuple(lev.get_skill(code).uses_this_turn for code in observations['settlements']), (1, 1, 1))
        atomic_json(Path('outcome.json'), observations | {'final_hp': [near.current_hp, beyond.current_hp,
                                                                     edge.current_hp, witness.current_hp]})

    @staticmethod
    def native_browser():
        root = Path(project_anchor).resolve().parents[1]
        view = quickjs.Context()
        view.eval("""
            const state = {selectedActionCode:null, stagedPayload:null};
            let action = null;
            let unconfirmedSubmissions = 0;
            function selectAction(snapshot) {
                action = snapshot;
                state.selectedActionCode = action.code;
                state.stagedPayload = null;
            }
            const positionKey = p => p.x + "," + p.y;
            const positionsToSet = cells => new Set(cells.map(positionKey));
            const targetIdsToSet = ids => new Set(ids);
            const hoveredAction = () => action;
            const selectedAction = hoveredAction;
            const canInteract = () => true;
            const isGameOver = () => false;
            const isRespawnMode = () => false;
            const isChainMode = () => false;
            const isDamageChoiceMode = () => false;
            const unitById = () => null;
            const inspectBoardUnit = () => {};
            const render = () => {};
            const performAction = () => { unconfirmedSubmissions += 1; };
        """)
        fingerprints = {}
        for name in ('targeting.js', 'board-input.js'):
            raw = (root / 'static/tactical' / name).read_bytes()
            fingerprints[name] = sha256(raw).hexdigest()
            view.eval('\n'.join(line.removeprefix('export ') for line in raw.decode('utf-8').splitlines()
                                if not line.startswith('import ')))
        return view, fingerprints
