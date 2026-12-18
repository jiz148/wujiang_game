"""R182 finishes the committed chain segments before checking victory."""

from pathlib import Path

from hero_audit_firegate_detonation import FiregateDetonationAudit
from wujiang.tactical.heroes.firegate import blast_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FiregateDetonationEnd(FiregateDetonationAudit):
    def chain_finishes_declared_friendly_hit_and_cleanup_before_victory(self):
        actor, enemy, ally = (create_hero(code, side) for code, side in (
            ('excel_r182', 1), ('bard', 2), ('bard', 1)))
        board = self.board([(actor, 1, 1), (enemy, 5, 2), (ally, 5, 4)],
                           (actor, enemy, ally), width=8, height=7)
        self.health(enemy, 0.5)
        self.health(ally, 0.5)
        self.stage(board, actor, (5, 2), (5, 4))
        self.assertIs(board.current_turn_unit(), actor)
        self.assertEqual(([unit.unit_id for unit in board.hero_units(2)], board.winner), ([enemy.unit_id], None))
        self.assertEqual([point.cell for point in blast_points(board)], [enemy.position, ally.position])
        caster_hp = actor.current_hp

        command = self.skill(actor, self.chain)
        self.play(board, command)
        events = [(event['kind'], event.get('target_unit_id'), event.get('actor_player_id'))
                  for event in board.summary_events if event['kind'] in {'defeat', 'match_end'}]
        final_logs = [line for line in board.logs if line in ('场地效果【爆炸点】结束。', '玩家 1 获胜。')]
        remaining = [point.point_id for point in blast_points(board)]
        defeated = [unit.unit_id for unit in board.destroyed_units]
        atomic_json(Path('outcome.json'), dict(action=command, enemy=enemy.unit_id, ally=ally.unit_id,
                    defeated=defeated, remaining_points=remaining, victory=board.winner,
                    events=events, clear_and_victory_logs=final_logs))
        self.assertEqual(defeated, [enemy.unit_id, ally.unit_id])
        self.assertEqual((actor.alive, actor.current_hp, remaining, board.winner), (True, caster_hp, [], 1))
        self.assertEqual(events, [('defeat', enemy.unit_id, 1), ('defeat', ally.unit_id, 1), ('match_end', None, 1)])
        self.assertEqual(final_logs, ['场地效果【爆炸点】结束。', '场地效果【爆炸点】结束。', '玩家 1 获胜。'])
