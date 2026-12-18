"""A committed R182 chain completes after its first explosion kills the caster."""

from pathlib import Path

from hero_audit_firegate_detonation import FiregateDetonationAudit
from wujiang.tactical.heroes.firegate import blast_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FiregateDetonationCasterDeath(FiregateDetonationAudit):
    def observe_committed_points_after_the_first_hit_defeats_the_caster(self):
        actor, reserve, enemy = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(actor, 1, 2), (reserve, 1, 5), (enemy, 6, 2)],
                           (actor, enemy, reserve), width=8, height=7)
        actor.base_stats.defense = 4
        self.health(actor, 0.5)
        self.health(enemy, 6)
        self.stage(board, actor, (1, 2), (6, 2))
        opening = [(point.point_id, point.cell.to_dict()) for point in blast_points(board)]
        cast = self.skill(actor, self.chain)
        declaration = board.build_queued_action(cast)
        self.assertEqual(opening, [(1, {'x': 1, 'y': 2}), (2, {'x': 6, 'y': 2})])
        self.assertEqual(declaration.payload['firegate_point_ids'], [1, 2])
        self.assertCountEqual(declaration.target_unit_ids, (actor.unit_id, enemy.unit_id))
        self.assertEqual([unit.unit_id for unit in board.hero_units(1)], [actor.unit_id, reserve.unit_id])
        self.assertIsNone(board.winner)
        before = enemy.current_hp

        self.play(board, cast)
        remaining = [(point.point_id, point.cell.to_dict()) for point in blast_points(board)]
        defeated = [unit.unit_id for unit in board.destroyed_units]
        atomic_json(Path('outcome.json'), dict(cast=cast, declared_point_ids=declaration.payload['firegate_point_ids'],
                    actor_id=actor.unit_id, actor_alive=actor.alive, actor_hp=actor.current_hp,
                    enemy_hp_before=before, enemy_hp_after=enemy.current_hp, enemy_damage=before-enemy.current_hp,
                    reserve_alive=reserve.alive, defeated=defeated, remaining=remaining, winner=board.winner))
        self.assertFalse(actor.alive)
        self.assertNotIn(actor.unit_id, board.units)
        self.assertIn(actor.unit_id, defeated)
        self.assertTrue(reserve.alive)
        self.assertIsNone(board.winner)
        self.assertEqual((enemy.current_hp, remaining), (5.5, []))
