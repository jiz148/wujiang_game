"""Temporary R198 edge fixture for an observed traditional evasion chain."""

from hero_audit_cycle_common import CycleCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class CycleEvasionBoundary(CycleCommonAudit):
    def evasion_at_a_corner_rejects_occupied_and_two_cell_landings(self):
        rider, enemy, ally = (create_hero(code, side) for code, side in
                             (("excel_r198", 1), ("bard", 2), ("bard", 1)))
        origin, escape = core.Position(0, 0), core.Position(1, 1)
        board = self.make_board([(rider, 0, 0), (ally, 0, 1), (enemy, 1, 0)], (enemy, rider, ally))
        rider.current_hp, rider.current_mana = 0.25, 0.5
        ally.current_mana = enemy.current_mana = 0
        enemy.base_stats.attack = 10
        incoming = self.attack(enemy, rider)
        board.perform_action(incoming)
        self.assertIsNotNone(board.pending_chain)
        self.assertEqual(board.pending_chain.current_unit_id(), rider.unit_id)
        offer = next(item for item in board.reaction_snapshot_for(rider)["actions"] if item["action_code"] == "evasion")
        self.assertCountEqual(offer["preview"]["cells"], [escape.to_dict()])

        def react(cell):
            return dict(type="chain_react", unit_id=rider.unit_id, action_code="evasion", **cell.to_dict())

        skill = rider.get_skill("evasion")
        for target in (origin, ally.position, enemy.position, core.Position(0, 2), core.Position(-1, 0)):
            with self.assertRaises(core.ActionError):
                board.perform_action(react(target))
            self.assertEqual((rider.position, rider.current_mana, rider.current_hp, skill.uses_this_turn),
                             (origin, 0.5, 0.25, 0))
        self.play(board, react(escape))
        self.assertEqual((rider.position, rider.current_mana, rider.current_hp, skill.uses_this_turn,
                          rider.normal_move_actions_used), (escape, 0, 0.25, 1, 0))
        self.assertIsNone(board.pending_chain)
