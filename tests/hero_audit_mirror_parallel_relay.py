"""Two live mirror paths created by one real compound move."""

from pathlib import Path

from hero_audit_mirror_movement import MirrorMovementAudit
from hero_audit_mirror_reciprocal import ReciprocalMovementTrace
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.guardian_dizheng import StarAdvanceSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MirrorParallelRelayAudit(MirrorMovementAudit):
    def compound_move_preserves_independent_relays(self):
        first, first_partner, second, second_partner = (
            create_hero('excel_r165', side) for side in (1, 2, 1, 2)
        )
        caster = create_hero('bard', 1)
        advance = StarAdvanceSkill().bind(caster)
        caster.skills.append(advance)
        first.name = '守护灵。银座甲'
        second.name = '守护灵。银座乙'
        pieces = (
            (first, 1, 2), (first_partner, 3, 1),
            (second, 3, 2), (second_partner, 4, 1), (caster, 0, 0),
        )
        battle = core.Battle(width=6, height=10)
        for unit, x, y in pieces:
            battle.add_unit(unit, core.Position(x, y))
        battle.blocked_cells.update({(1, 8), (3, 7)})
        battle.configure_turn_order([unit.unit_id for unit, _, _ in pieces])
        battle.start_battle()

        links = ((first, first_partner), (first_partner, first),
                 (second, second_partner), (second_partner, second))
        for owner, partner in links:
            self.play(battle, self.cast(owner, partner))
            self.end(battle, owner)
        for owner, partner in links:
            self.assertEqual(owner.get_status('镜面移动').target_id, partner.unit_id)

        affected = (first, first_partner, second, second_partner)
        path = Path('outcome.json')
        record = dict(moves=[])
        trace = ReciprocalMovementTrace(path, record, {unit.unit_id for unit in affected})
        caster.add_status(trace, source=caster)
        action = dict(type='skill', unit_id=caster.unit_id, skill_code=advance.code,
                      target_unit_ids=[first.unit_id, second.unit_id], direction=dict(dx=0, dy=1))
        self.assertIs(battle.current_turn_unit(), caster)
        self.play(battle, action)
        positions = [unit.position.to_dict() for unit in affected]
        atomic_json(path, dict(action=action, moves=record['moves'], positions=positions,
                               pending_followups=len(battle.pending_followup_actions)))

        moves = record['moves']
        self.assertEqual([(move['unit_id'], move['end']['y']) for move in moves[:8]], [
            (first.unit_id, 5), (second.unit_id, 5),
            (first_partner.unit_id, 2), (second_partner.unit_id, 2),
            (first.unit_id, 6), (first_partner.unit_id, 3),
            (first.unit_id, 7), (first_partner.unit_id, 4),
        ])
        self.assertTrue(all('star_advance' in move['tags'] for move in moves[:2]))
        self.assertTrue(all('mirror_movement_follow' in move['tags'] for move in moves[2:]))
        # The second root still occupies (3,5) when the first path reaches it.
        # Matching any pending continuation frees the cell too early.
        self.assertEqual(positions, [dict(x=1, y=7), dict(x=3, y=4),
                                     dict(x=3, y=6), dict(x=4, y=5)])
        self.assertEqual(advance.uses_this_battle, 1)
        self.assertIsNone(battle.pending_chain)
        self.assertFalse(battle.pending_followup_actions)
