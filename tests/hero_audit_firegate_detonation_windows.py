"""R182 detonation reactions preserve the declared targets and point IDs."""

from pathlib import Path

from hero_audit_firegate_detonation import FiregateDetonationAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.firegate import FiregateBlastPoint, blast_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FiregateReactionWitness(core.Trait):
    """Put a later entrant and independent point on the tile vacated by real evasion."""

    def __init__(self, skill_code, evader, entrant):
        super().__init__('爆破声明后见证')
        self.skill_code = skill_code
        self.evader = evader.unit_id
        self.entrant = entrant.unit_id
        self.old_cell = evader.position
        self.late_id = None

    def on_chain_reaction_resolved(self, battle, declared, reaction):
        origin = declared.payload.get('origin_skill_code') or declared.payload.get('skill_code')
        if (origin != self.skill_code
                or reaction.actor_id != self.evader or reaction.payload.get('action_code') != 'evasion'):
            return
        late = battle.get_unit(self.entrant)
        battle.move_unit(late, self.old_cell, via_skill=True, forced=True, triggered_by_reaction=True,
                         straight_only=True, max_distance=1)
        self.late_id = max(point.point_id for point in blast_points(battle)) + 1
        source = self.owner
        battle.add_field_effect(FiregateBlastPoint(source.unit_id, self.old_cell, self.late_id), source=source)


class FiregateDetonationWindows(FiregateDetonationAudit):
    def staged_detonation_window(self, skill_code, expected_original_survivors):
        actor, evader, entrant = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('excel_r168', 2), ('elite_soldier', 2)))
        board = self.board([(actor, 1, 3), (evader, 5, 3), (entrant, 5, 2)],
                           (actor, evader), width=10, height=8)
        self.health(evader, 20)
        self.health(entrant, 20)
        evader.current_mana = 0.5
        self.stage(board, actor, (5, 3), (5, 3), (8, 5))
        witness = FiregateReactionWitness(skill_code, evader, entrant)
        actor.traits.append(witness.bind(actor))
        cast = self.skill(actor, skill_code, **({'x': 5, 'y': 3} if skill_code == self.focus else {}))
        board.perform_action(cast)
        self.assertIsNotNone(board.pending_chain)
        declared = board.pending_chain.queued_action
        self.assertEqual(declared.payload.get('origin_skill_code') or declared.payload.get('skill_code'), skill_code)
        self.assertEqual(declared.target_unit_ids, [evader.unit_id])
        self.assertEqual(board.pending_chain.current_unit_id(), evader.unit_id)
        self.assertIn('evasion', [row['action_code'] for row in board.reaction_snapshot_for(evader)['actions']])
        self.assertEqual([p.point_id for p in blast_points(board)], [1, 2, 3])
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=6, y=3))
        survivors = [point.point_id for point in blast_points(board)]
        atomic_json(Path('outcome.json'), dict(cast=cast, old_recipient=evader.unit_id, late_recipient=entrant.unit_id,
                    escaped_position=evader.position.to_dict(), escaped_hp=evader.current_hp,
                    late_position=entrant.position.to_dict(), late_hp=entrant.current_hp,
                    late_point=witness.late_id, remaining_ids=survivors))
        self.assertEqual((evader.position, evader.current_hp, evader.current_mana), (core.Position(6, 3), 20, 0))
        self.assertEqual(entrant.position, core.Position(5, 3))
        self.assertEqual((entrant.current_hp, witness.late_id, survivors), (20, 4, [*expected_original_survivors, 4]))

    def chain_uses_original_recipients_and_point_ids_after_real_evasion(self):
        self.staged_detonation_window(self.chain, [])

    def focus_uses_original_recipients_and_point_ids_after_real_evasion(self):
        self.staged_detonation_window(self.focus, [3])
