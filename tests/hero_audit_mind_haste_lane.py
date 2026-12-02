"""Constrain the R152 Shensu control to the relevant approach lane."""

from hero_audit_mind_shared import MindShared


class MindHasteLane(MindShared):
    def make_board(self, pieces, turn_order):
        battle = super().make_board(pieces, turn_order)
        battle.blocked_cells.add((3, 5))
        return battle

    def narrow_lane(self):
        self.haste_free_choice()
