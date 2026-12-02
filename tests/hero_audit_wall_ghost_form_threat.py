"""Evaluate the form when nearby opponents have no mana worth draining."""

from hero_audit_wall_ghost_terrain import WallGhostTerrainAudit


class WallGhostFormThreat(WallGhostTerrainAudit):
    def make_board(self, pieces, turn_order):
        battle = super().make_board(pieces, turn_order)
        for enemy in battle.enemy_units(1):
            enemy.current_mana = 0
        return battle

    def near_threat_without_drain(self):
        self.form_four_owner_turns()
