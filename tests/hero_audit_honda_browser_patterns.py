"""R212 clicks real clipped patterns and settles the submitted actions."""

import json

from hero_audit_honda_charge_rules import HondaChargeRules, create_hero
from hero_audit_trident_input_edges import TridentInputEdges


class HondaBrowserPatterns(HondaChargeRules):
    def browser_declares_clipped_drill_and_both_real_large_variants(self):
        observations = []
        for code, fee in (('strong_drill', 0), ('large_pierce', 1.5), ('large_dragon_breath', 2)):
            owner, foe = [create_hero(kind, side) for kind, side in (('excel_r212', 1), ('bard', 2))]
            board = self.arena([(owner, 2, 5), (foe, 0, 5)], (owner, foe))
            if fee:
                self.play(board, self.skill(owner, 'honda_limit_release', x=2, y=5))
            foe.current_hp = foe.max_health = 8
            foe.base_stats.defense, foe.current_mana = owner.stat('attack'), 0
            mana = owner.current_mana
            ys = (4, 5, 6) if code == 'large_dragon_breath' else (5,)
            cells = [dict(x=x, y=y) for x in (0, 1) for y in ys]
            action = self.skill(owner, code, cells=cells)
            entry = board.skill_action_entry(owner, owner.get_skill(code))
            self.assertTrue(entry['available'])
            self.assertEqual(entry['preview']['selection']['mode'], 'pattern_cells')
            self.assertTrue(any({tuple(cell.values()) for cell in pattern} == {tuple(cell.values()) for cell in cells}
                                for pattern in entry['preview']['selection']['patterns']))
            view, hashes = TridentInputEdges.browser_targeting(owner.unit_id)
            view.eval('selectAction(...' + json.dumps([entry, owner.unit_id]) + ')')
            first, *remainder = cells
            view.eval(f"onBoardClick({first['x']}, {first['y']}, null)")
            self.assertFalse(view.eval('canCompleteTargetSelection()'))
            view.eval('clickConfirm()')
            self.assertEqual(view.eval('submissions.length'), 0)
            view.eval('onBoardClick(14, 14, null)')
            self.assertEqual(json.loads(view.eval('JSON.stringify(stagedPatternCells())')), [first])
            for cell in remainder:
                view.eval(f"onBoardClick({cell['x']}, {cell['y']}, null)")
            self.assertTrue(view.eval('canCompleteTargetSelection()'))
            view.eval('clickConfirm()')
            actual = json.loads(view.eval('JSON.stringify(submissions[0])'))
            self.assertEqual(actual, action)
            self.assertEqual(board.build_queued_action(actual).target_unit_ids, [foe.unit_id])
            self.play(board, actual)
            self.assertEqual((foe.current_hp, owner.current_mana), (7.5, mana - fee))
            observations.append(dict(skill=code, browser_payload=actual, actual_fee=fee,
                                     final_enemy_hp=foe.current_hp, exact_js_source_sha256=hashes))
        self.evidence(cases=observations)
