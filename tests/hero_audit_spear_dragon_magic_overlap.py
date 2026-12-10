"""R204 Rage plus an independently expiring production immunity source."""

from hero_audit_spear_dragon_native_edges import SpearDragonNativeEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero


class SpearDragonRageOverlap(SpearDragonNativeEdges):
    def earlier_temporary_robe_immunity_does_not_outlive_both_skills(self):
        spear, robe, rewriter, enemy = (create_hero(code, side) for code, side in (
            ('excel_r204', 1), ('excel_r029', 1), ('excel_r380', 1), ('bard', 2)))
        board = self.fixture([(spear, Position(6, 6)), (robe, Position(5, 6)),
                              (rewriter, Position(4, 6)), (enemy, Position(9, 9))],
                             (robe, rewriter, spear, enemy))
        self.assertFalse(robe.magic_immunity)
        self.play(board, self.skill(robe, 'infinite_robe'))
        self.assertTrue(robe.magic_immunity)
        robe_status = '魔免（来自无限法袍）'
        self.assertTrue(robe.has_status(robe_status))
        self.advance(board, rewriter)
        self.play(board, self.skill(rewriter, 'moon_dark_side', target_unit_id=robe.unit_id,
                                    option_code='古龙'))
        self.assertEqual(robe.race, '古龙')
        self.advance(board, spear)
        self.play(board, self.skill(spear, 'spear_dragon_rage'))
        rage_status = '矛星龙怒'
        self.assertTrue(robe.has_status(rage_status))
        clocks = []
        for _ in range(4):
            self.advance(board, spear)
            clocks.append((robe.has_status(robe_status), robe.has_status(rage_status),
                           robe.magic_immunity))
        self.outcome(robe_race=robe.race, clocks=clocks, final_magic=robe.magic_immunity)
        self.assertIn((False, True, True), clocks)
        self.assertEqual(clocks[-1], (False, False, False))

