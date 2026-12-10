"""Run the normal Pierce frontend proof with Spartacus' own action snapshot."""

from hero_audit_dao_pierce_staging import DaoPierceStaging
from wujiang.tactical.heroes.registry import create_hero


class SpartacusPierceStaging(DaoPierceStaging):
    def pierce_board(self):
        owner = create_hero('excel_r196', 1)
        near, far, edge, outside = (create_hero('bard', 2) for _ in range(4))
        board = self.make_board([(owner, 1, 5), (near, 2, 5), (far, 3, 5), (edge, 0, 5), (outside, 4, 6)],
                                (owner, edge))
        for enemy in (near, far, edge, outside):
            enemy.current_mana, enemy.dodge_charges = 0, 0
            enemy.base_stats.defense = 3
        near.current_hp = far.current_hp = 0.25
        return board, owner, (near, far, edge, outside), []
