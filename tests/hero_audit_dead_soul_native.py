"""R160 actual browser cell staging for Machine Gun and sword-synergy Pierce."""

import json
from pathlib import Path
import unittest

from hero_audit_dead_soul_common import DeadSoulCommon
from hero_audit_lev_native import LevNativeGrids
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class DeadSoulNativeGrids(unittest.TestCase):
    def native_machine_gun_and_team_pierce_submit_the_highlighted_cells(self):
        board = core.Battle(width=9, height=8)
        owner = create_hero('excel_r160', 1)
        ally = create_hero('elite_soldier', 1)
        first, second, third, witness = (create_hero('elite_soldier', 2) for _ in range(4))
        swords = [create_hero(code, 1) for code in ('excel_r047', 'excel_r055')]
        pieces = [(owner, 1, 4), (ally, 0, 4), (first, 2, 4), (second, 3, 4),
                  (third, 4, 4), (witness, 5, 4), (swords[0], 3, 6), (swords[1], 6, 6)]
        for unit, x, y in pieces:
            board.add_unit(unit, core.Position(x, y))
        board.configure_turn_order([owner.unit_id, first.unit_id])
        board.start_battle()
        for unit in (first, second, third, witness, ally):
            unit.max_health = unit.current_hp = 8
            unit.base_stats.defense = 1
            unit.current_mana = 0
        owner.current_mana = 0
        team = 'chess_synergy_pierce'
        bond = DeadSoulCommon.sword_tier([owner, *swords])
        self.assertEqual(bond['tier'], 1)
        DeadSoulCommon.apply_sword_tier(board, bond)
        self.assertIn(team, owner.skill_map())
        view, hashes = LevNativeGrids.native_browser()
        artifact = dict(native_source_sha256=hashes, stages={}, settlements={})

        def select(code):
            entry = next(item for item in board.action_snapshot_for(owner)['actions'] if item['code'] == code)
            self.assertTrue(entry['available'])
            self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
            view.eval('selectAction(' + json.dumps(entry) + ')')

        def click(name, x, y, expected, *, ready, target=None):
            args = [x, y, {'id': target.unit_id} if target is not None else None]
            view.eval('onBoardClick(...' + json.dumps(args) + ')')
            cells, highlighted, selectable, actual_ready = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(), [...currentPreview().secondaryCellKeys], '
                '[...currentPreview().cellKeys], canCompleteTargetSelection()])'))
            self.assertCountEqual(highlighted, expected)
            self.assertEqual(actual_ready, ready)
            artifact['stages'][name] = dict(cells=cells, highlighted=highlighted, selectable=selectable,
                                             ready=actual_ready)
            return cells

        def settle(name, code, cells, recipients):
            self.assertTrue(view.eval('canCompleteTargetSelection()'))
            self.assertEqual(view.eval('unconfirmedSubmissions'), 0)
            declared = dict(type='skill', unit_id=owner.unit_id, skill_code=code, cells=cells)
            action = board.build_queued_action(declared)
            self.assertCountEqual(action.target_cells, [core.Position(**cell) for cell in cells])
            self.assertCountEqual(action.target_unit_ids, [unit.unit_id for unit in recipients])
            mana = owner.current_mana
            board.perform_action(declared)
            for _ in range(8):
                if board.pending_chain is None:
                    break
                board.perform_action({'type': 'chain_skip'})
            self.assertIsNone(board.pending_chain)
            self.assertEqual((owner.current_mana, owner.get_skill(code).uses_this_turn), (mana, 1))
            artifact['settlements'][name] = dict(action=declared, recipients=action.target_unit_ids,
                                                  target_hp=[unit.current_hp for unit in recipients], mana=mana)

        select('machine_gun')
        click('gun-first', 2, 4, ['2,4'], ready=False, target=first)
        click('gun-second', 3, 4, ['2,4', '3,4'], ready=False, target=second)
        self.assertIn('4,4', artifact['stages']['gun-second']['selectable'])
        self.assertNotIn('4,5', artifact['stages']['gun-second']['selectable'])
        click('gun-off-line', 4, 5, ['2,4', '3,4'], ready=False)
        line = click('gun-third', 4, 4, ['2,4', '3,4', '4,4'], ready=True, target=third)
        settle('gun-line', 'machine_gun', line, (first, second, third))
        self.assertEqual(tuple(unit.current_hp for unit in (first, second, third, witness, ally)), (7, 7, 7, 8, 8))

        select(team)
        click('team-first', 2, 4, ['2,4'], ready=False, target=first)
        click('team-second', 3, 4, ['2,4', '3,4'], ready=True, target=second)
        click('team-remove-second', 3, 4, ['2,4'], ready=False, target=second)
        click('team-remove-first', 2, 4, [], ready=False, target=first)
        clipped = click('team-edge', 0, 4, ['0,4'], ready=True, target=ally)
        settle('team-edge', team, clipped, (ally,))
        self.assertEqual((ally.current_hp, first.current_hp, second.current_hp, witness.current_hp), (7, 7, 7, 8))

        board.perform_action({'type': 'end_turn'})
        self.assertIs(board.current_turn_unit(), first)
        board.perform_action({'type': 'end_turn'})
        if board.pending_damage_choice is not None:
            prompt = board.pending_damage_choice
            self.assertEqual(prompt['choice_context']['skill_code'], 'hungry_soul_rewind')
            board.perform_action(dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id='decline'))
        self.assertIsNone(board.pending_damage_choice)
        self.assertIs(board.current_turn_unit(), owner)
        select('machine_gun')
        clipped = click('gun-edge', 0, 4, ['0,4'], ready=True, target=ally)
        settle('gun-edge', 'machine_gun', clipped, (ally,))
        self.assertEqual(tuple(unit.current_hp for unit in (first, second, third, witness, ally)), (7, 7, 7, 8, 6))
        atomic_json(Path('outcome.json'), artifact)
