"""R176 own defensive reaction during an actual late turn-end effect."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SeaKnockbackEdges(MirrorCommonAudit):
    def late_knockback_respects_an_occupied_cell_and_drops_the_unused_shield(self):
        def resolve(*, occupied):
            caster, owner, neighbor, obstacle = [create_hero(code, side) for code, side in (
                ("excel_r173", 2), ("excel_r176", 1), ("elite_soldier", 1), ("elite_soldier", 1))]
            units = [(caster, 4, 3), (owner, 10, 4), (neighbor, 10, 5)]
            if occupied:
                units.append((obstacle, 10, 6))
            board = self.make_board(units, (caster, owner))
            owner.current_hp = owner.max_health = 5
            owner.magic_immunity = True
            cells = [dict(x=x, y=y) for x in range(7, 13) for y in range(2, 8)]
            self.play(board, self.skill(caster, "fire_vortex", cells=cells))
            self.advance(board, owner)
            owner.current_mana = 1
            self.assertEqual(owner.total_shields(), 0)
            board.perform_action({"type": "end_turn"})
            window = board.pending_chain
            self.assertIsNotNone(window)
            self.assertEqual(window.queued_action.payload["effect_code"], "fire_vortex")
            self.assertEqual(window.current_unit_id(), owner.unit_id)
            self.assertIn("knockback", {option.action_code for option in window.options_by_unit[owner.unit_id]})
            self.play(board, dict(type="chain_react", unit_id=owner.unit_id, action_code="knockback"))
            self.assertIsNot(board.current_turn_unit(), owner)
            self.assertEqual((owner.current_hp, owner.current_mana), (5, 0))
            return [neighbor.position.to_dict(), owner.total_shields()]

        open_lane = resolve(occupied=False)
        blocked_lane = resolve(occupied=True)
        atomic_json(Path("outcome.json"), dict(open=open_lane, occupied=blocked_lane))
        self.assertEqual(open_lane, [core.Position(10, 6).to_dict(), 0])
        self.assertEqual(blocked_lane, [core.Position(10, 5).to_dict(), 0])
