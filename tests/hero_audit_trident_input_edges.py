"""R210 actual browser staged Pierce and funded repeat-Harden boundaries."""

from hashlib import sha256
import json
from pathlib import Path

import quickjs

from hero_audit_trident_common import Position, TridentCommon, core, create_hero


class TridentInputEdges(TridentCommon):
    @staticmethod
    def browser_targeting(actor_id):
        root = Path(__file__).resolve().parents[1] / 'static'
        view = quickjs.Context()
        view.eval("""
            const state = {selectedUnitId: null, selectedActionCode: null, stagedPayload: null};
            let action = null;
            const submissions = [];
            function selectAction(snapshot, actor) {
                action = snapshot;
                state.selectedUnitId = actor;
                state.selectedActionCode = snapshot.code;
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
            const performAction = payload => submissions.push(payload);
        """)
        hashes = {}
        for name in ('tactical/targeting.js', 'tactical/board-input.js'):
            raw = (root / name).read_bytes()
            hashes[name] = sha256(raw).hexdigest()
            view.eval('\n'.join(line.removeprefix('export ') for line in raw.decode('utf-8').splitlines()
                                if not line.startswith('import ')))
        name = 'core/events.js'
        raw = (root / name).read_bytes()
        hashes[name] = sha256(raw).hexdigest()
        start = '$("complete-targeting").addEventListener("click", '
        stop = '$("cancel-targeting").addEventListener("click", '
        handler = raw.decode('utf-8').split(start, 1)[1].split(stop, 1)[0].strip()
        if not handler.endswith(');'):
            raise ValueError('Unexpected Complete Targeting listener structure')
        view.eval('const clickConfirm = ' + handler.removesuffix(');') + ';')
        view.eval('state.selectedUnitId = ' + json.dumps(actor_id))
        return view, hashes

    def browser_pierce_clicks_emit_real_full_and_clipped_declarations_and_reject_malformed(self):
        owner = create_hero('excel_r210', 1)
        near, far, edge, witness = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(owner, 1, 5), (near, 2, 5), (far, 3, 5), (edge, 0, 5), (witness, 4, 5)],
                           (owner, near, far, edge, witness))
        self.assertEqual(len(board.all_units()), 30)
        owner.current_mana = 4
        skill = owner.get_skill('pierce')
        for target in (near, far, edge, witness):
            target.current_hp = target.max_health = 8
            target.base_stats.defense, target.current_mana = 4, 0
        view, hashes = self.browser_targeting(owner.unit_id)
        observations = {}

        def select():
            entry = board.skill_action_entry(owner, skill)
            self.assertTrue(entry['available'])
            self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
            view.eval('selectAction(...' + json.dumps([entry, owner.unit_id]) + ')')

        def click(label, x, y, target, wanted, complete):
            view.eval('onBoardClick(...' + json.dumps([x, y, {'id': target.unit_id}]) + ')')
            cells, highlights, legal, ready = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(), [...currentPreview().secondaryCellKeys], '
                '[...currentPreview().cellKeys], canCompleteTargetSelection()])'))
            self.assertCountEqual(highlights, wanted)
            self.assertEqual(ready, complete)
            observations[label] = dict(staged=cells, highlighted=highlights, selectable=legal, ready=ready)
            return cells, legal

        def payload(*coordinates):
            return self.skill(owner, 'pierce', cells=[dict(x=x, y=y) for x, y in coordinates])

        def snapshot():
            return (owner.current_mana, skill.uses_this_turn,
                    [unit.current_hp for unit in (near, far, edge, witness)], board.pending_chain)

        self.save_board(board, owner, '实际静态前端点格、完成选择和后端同盘结算，两格普通直线与贴边一格，并实拒形格畸形。')
        malformed = [payload((2, 5)), payload((2, 5), (4, 5)), payload((3, 5), (4, 5)),
                     payload((-1, 5), (0, 5)), self.skill(owner, 'pierce', target_unit_id=near.unit_id)]
        initial = snapshot()
        for invalid in malformed:
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
            self.assertEqual(snapshot(), initial)

        select()
        _, eligible = click('interior_first', 2, 5, near, ['2,5'], False)
        self.assertIn('3,5', eligible)
        self.assertNotIn('4,5', eligible)
        click('ignored_gapped_click', 4, 5, witness, ['2,5'], False)
        view.eval('clickConfirm()')
        self.assertEqual(view.eval('submissions.length'), 0)
        cells, _ = click('interior_second', 3, 5, far, ['2,5', '3,5'], True)
        self.assertEqual(cells, [near.position.to_dict(), far.position.to_dict()])
        view.eval('clickConfirm()')
        full = json.loads(view.eval('JSON.stringify(submissions[0])'))
        self.assertEqual(full, payload((2, 5), (3, 5)))
        queued = board.build_queued_action(full)
        self.assertCountEqual(queued.target_unit_ids, [near.unit_id, far.unit_id])
        self.assertCountEqual(queued.target_cells, [Position(2, 5), Position(3, 5)])
        self.play(board, full)
        self.assertEqual(snapshot(), (2.5, 1, [7.5, 7.5, 8, 8], None))

        select()
        cells, _ = click('edge_one_cell', 0, 5, edge, ['0,5'], True)
        self.assertEqual(cells, [edge.position.to_dict()])
        view.eval('clickConfirm()')
        self.assertEqual(view.eval('submissions.length'), 2)
        clipped = json.loads(view.eval('JSON.stringify(submissions[1])'))
        self.assertEqual(clipped, payload((0, 5)))
        queued = board.build_queued_action(clipped)
        self.assertEqual((queued.target_cells, queued.target_unit_ids), ([Position(0, 5)], [edge.unit_id]))
        self.play(board, clipped)
        self.assertEqual(snapshot(), (1, 2, [7.5, 7.5, 7.5, 8], None))
        self.evidence(stages=observations, actual_browser_payloads=[full, clipped], malformed_rejected=malformed,
                      real_final_hp=snapshot()[2], final_mana=1, source_sha256=hashes)

    def hardened_effect_refuses_same_own_repeat_with_mana_and_stays_nonstacking_until_expiry(self):
        owner, enemy = [create_hero(code, side) for code, side in (('excel_r210', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (enemy, 9, 5)], (owner, enemy))
        owner.current_mana = 4
        code = 'harden'
        skill = owner.get_skill(code)
        action = self.skill(owner, code)
        self.save_board(board, owner, '真实变硬后仍有3魔，第二次直接声明拒绝且状态不延长；两次本人轮推进后重新付费。')
        self.play(board, action)
        status = owner.get_status('变硬')
        turn = board.turn_number
        self.assertEqual((owner.stat('defense'), owner.current_mana, status.duration, skill.uses_this_turn),
                         (4, 3, 2, 1))
        self.assertGreaterEqual(owner.current_mana, skill.mana_cost_for_payload(board, owner, action))
        self.assertFalse(board.skill_action_entry(owner, skill)['available'])
        with self.assertRaises(core.ActionError):
            board.perform_action(action)
        self.assertEqual((board.turn_number, owner.stat('defense'), owner.current_mana,
                          owner.get_status('变硬'), status.duration, skill.uses_this_turn, board.pending_chain),
                         (turn, 4, 3, status, 2, 1, None))
        self.advance(board, owner)
        self.assertEqual((owner.stat('defense'), owner.current_mana, status.duration), (4, 3, 1))
        with self.assertRaises(core.ActionError):
            board.perform_action(action)
        self.assertEqual(owner.current_mana, 3)
        self.advance(board, owner)
        self.assertIsNone(owner.get_status('变硬'))
        self.assertEqual(owner.stat('defense'), 3)
        self.play(board, action)
        self.assertEqual((owner.stat('defense'), owner.current_mana, owner.get_status('变硬').duration), (4, 2, 2))
        self.evidence(same_turn_repeat_rejected_with_mana=3, no_cost_no_refresh=True,
                      still_active_owner_turn_rejected=True, renewed_after_two_own_starts=True)
