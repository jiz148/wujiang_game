"""R213 paid mounted-rider Pierce through production browser targeting and settlement."""

import json

from hero_audit_trident_input_edges import TridentInputEdges
from hero_audit_yasha_mount import YashaMount
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class YashaBrowserPierce(YashaMount):
    def real_mounted_pierce_stages_interiors_and_submits_a_legal_single_edge_cell(self):
        rider = create_hero('excel_r213', 1)
        first, second, clip, witness = (create_hero('bard', 2) for _ in range(4))
        board = self.arena([(rider, (1, 5)), (first, (1, 4)), (second, (1, 3)),
                             (clip, (0, 5)), (witness, (1, 2))],
                            (rider, first, second, clip, witness), units=30)
        ship = board.mounted_unit_for(rider)
        self.assertIsNotNone(ship)
        self.assertIn(ship, board.current_turn_bundle_units())
        self.assertEqual((ship.summoner_id, ship.mount_owner_id), (rider.unit_id, rider.unit_id))
        self.assertEqual(set(board.unit_cells(ship)), {Position(x, y) for x in (1, 2) for y in (5, 6)})
        rider.current_mana = 4
        ship.current_hp = ship.max_health = 3
        bodies = (first, second, clip, witness)
        for body in bodies:
            body.current_hp = body.max_health = 8
            body.base_stats.defense, body.current_mana = 4, 0
        skill = rider.get_skill('pierce')
        self.assertEqual((skill.mana_cost, rider.stat('attack'), ship.current_mana), (1.5, 3, 0))
        self.assertNotIn('pierce', ship.skill_map())
        self.save_board(board, rider, '真实乘骑时骑手穿刺向北正常两格，向西贴实际盘边可选一格，按骑手攻守资源结算。')
        view, hashes = TridentInputEdges.browser_targeting(rider.unit_id)
        stages = {}

        def actual_payload(*coords):
            return self.skill(rider, 'pierce', cells=[dict(x=x, y=y) for x, y in coords])

        def select():
            entry = board.skill_action_entry(rider, skill)
            self.assertTrue(entry['available'])
            self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
            view.eval('selectAction(...' + json.dumps([entry, rider.unit_id]) + ')')

        def click(label, body, highlighted, ready):
            view.eval('onBoardClick(...' + json.dumps([body.position.x, body.position.y, {'id': body.unit_id}]) + ')')
            cells, lights, options, complete = json.loads(view.eval(
                'JSON.stringify([stagedPatternCells(), [...currentPreview().secondaryCellKeys], '
                '[...currentPreview().cellKeys], canCompleteTargetSelection()])'))
            self.assertCountEqual(lights, highlighted)
            self.assertEqual(complete, ready)
            stages[label] = dict(staged=cells, highlighted=lights, selectable=options, ready=complete)
            return cells, options

        def state():
            return (rider.current_mana, skill.uses_this_turn, ship.current_hp, ship.current_mana,
                    ship.attacks_used, [unit.current_hp for unit in bodies])

        initial = state()
        for invalid in (actual_payload((1, 4)), actual_payload((1, 4), (1, 2)),
                        actual_payload((-1, 5), (0, 5))):
            with self.assertRaises(ActionError):
                board.perform_action(invalid)
            self.assertEqual(state(), initial)

        select()
        _, choices = click('interior_first', first, ['1,4'], False)
        self.assertIn('1,3', choices)
        self.assertNotIn('1,2', choices)
        click('gapped_click_ignored', witness, ['1,4'], False)
        view.eval('clickConfirm()')
        self.assertEqual(view.eval('submissions.length'), 0)
        self.assertEqual(state(), initial)
        cells, _ = click('interior_second', second, ['1,4', '1,3'], True)
        self.assertEqual(cells, [first.position.to_dict(), second.position.to_dict()])
        view.eval('clickConfirm()')
        full = json.loads(view.eval('JSON.stringify(submissions[0])'))
        self.assertEqual(full, actual_payload((1, 4), (1, 3)))
        queued = board.build_queued_action(full)
        self.assertEqual(queued.actor_id, rider.unit_id)
        self.assertCountEqual(queued.target_unit_ids, [first.unit_id, second.unit_id])
        self.play(board, full)
        self.assertEqual(state(), (2.5, 1, 3, 0, 0, [7.75, 7.75, 8, 8]))

        select()
        cells, _ = click('single_clipped_edge', clip, ['0,5'], True)
        self.assertEqual(cells, [clip.position.to_dict()])
        view.eval('clickConfirm()')
        self.assertEqual(view.eval('submissions.length'), 2)
        edge = json.loads(view.eval('JSON.stringify(submissions[1])'))
        self.assertEqual(edge, actual_payload((0, 5)))
        queued = board.build_queued_action(edge)
        self.assertEqual((queued.actor_id, queued.target_cells, queued.target_unit_ids),
                         (rider.unit_id, [Position(0, 5)], [clip.unit_id]))
        self.play(board, edge)
        self.assertEqual(state(), (1, 2, 3, 0, 0, [7.75, 7.75, 7.75, 8]))
        self.assertIs(board.mounted_unit_for(rider), ship)
        self.evidence(stages=stages, actual_browser_payloads=[full, edge], final_hp=state()[-1],
                      actual_rider_magic=1, hull_hp_unchanged=3, hull_attacks_spent=0,
                      actual_fee_each=1.5, scope='夜叉始终乘骑，骑手是施术者',
                      exact_js_source_sha256=hashes)
