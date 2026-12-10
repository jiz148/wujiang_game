"""Observe mutually linked silver mages through a bounded formal move."""

from pathlib import Path

from hero_audit_mirror_movement import MirrorMovementAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ReciprocalMovementTrace(core.StatusEffect):
    def __init__(self, path, record, unit_ids):
        super().__init__('互绑位移观测', '记录正式位移的起点、终点及类别。')
        self.path = path
        self.record = record
        self.unit_ids = unit_ids

    def on_unit_moved(self, battle, ctx):
        if ctx.unit.unit_id not in self.unit_ids:
            return
        self.record['moves'].append(dict(unit_id=ctx.unit.unit_id, start=ctx.start.to_dict(),
            end=ctx.end.to_dict(), forced=ctx.forced, via_skill=ctx.via_skill, tags=sorted(ctx.tags)))
        atomic_json(self.path, self.record)


class MirrorReciprocalAudit(MirrorMovementAudit):
    def reciprocal_links_stop_at_blocker(self):
        first, second = (create_hero('excel_r165', side) for side in (1, 2))
        blocker = create_hero('elite_soldier', 1)
        battle = self.make_board([(first, 4, 4), (second, 4, 8), (blocker, 7, 8)], (first, second))
        path = Path('outcome.json')
        casts = [self.cast(first, second), self.cast(second, first)]
        move = dict(type='move', unit_id=first.unit_id, path=[dict(x=5, y=4)])
        record = dict(actual_units=len(battle.all_units()), casts=casts, action=move,
                      blocker=blocker.position.to_dict(), moves=[], stage='first_link')
        atomic_json(path, record)
        self.play(battle, casts[0])
        self.end(battle, first)
        record['stage'] = 'second_link'
        atomic_json(path, record)
        self.play(battle, casts[1])
        self.end(battle, second)
        self.assertIs(battle.current_turn_unit(), first)
        self.assertEqual(first.get_status('镜面移动').target_id, second.unit_id)
        self.assertEqual(second.get_status('镜面移动').target_id, first.unit_id)

        trace = ReciprocalMovementTrace(path, record, {first.unit_id, second.unit_id})
        first.add_status(trace, source=first)
        record['stage'] = 'resolving_move'
        atomic_json(path, record)
        self.play(battle, move)
        record.update(stage='settled', additional_displacements=len(record['moves']) - 1,
                      relayed=len(record['moves']) > 2, positions=[unit.position.to_dict()
                      for unit in (first, second)], pending_followups=len(battle.pending_followup_actions))
        atomic_json(path, record)

        # All four forced relays resolve in order before the fifth is blocked.
        moves = record['moves']
        self.assertEqual(len(moves), 5)
        sides = (first, second)
        for index, entry in enumerate(moves):
            x, y = 4 + index // 2, 4 if index % 2 == 0 else 8
            self.assertEqual(entry['unit_id'], sides[index % 2].unit_id)
            self.assertEqual((entry['start'], entry['end']), (dict(x=x, y=y), dict(x=x + 1, y=y)))
            self.assertEqual((entry['forced'], entry['via_skill']), (index > 0, index > 0))
            self.assertEqual('mirror_movement_follow' in entry['tags'], index > 0)
        self.assertEqual((first.position, second.position), (core.Position(7, 4), core.Position(6, 8)))
        self.assertEqual((first.normal_move_actions_used, second.normal_move_actions_used), (1, 0))
        self.assertEqual(blocker.position, core.Position(7, 8))
        self.assertIsNone(battle.pending_chain)
        self.assertFalse(battle.pending_followup_actions)

    def opposing_path_steps_finish_each_relay(self):
        first, second = (create_hero('excel_r165', side) for side in (1, 2))
        battle = core.Battle(width=8, height=7)
        battle.add_unit(first, core.Position(3, 2))
        battle.add_unit(second, core.Position(3, 4))
        battle.configure_turn_order([first.unit_id, second.unit_id])
        battle.start_battle()
        self.play(battle, self.cast(first, second))
        self.end(battle, first)
        self.play(battle, self.cast(second, first))
        self.end(battle, second)
        self.assertIs(battle.current_turn_unit(), first)

        path = Path('outcome.json')
        record = dict(moves=[])
        first.add_status(ReciprocalMovementTrace(path, record, {first.unit_id, second.unit_id}), source=first)
        self.move(battle, first, (4, 2), (3, 2))
        relays = record['moves'][1:]
        directions = [entry['end']['x'] - entry['start']['x'] for entry in relays]
        self.assertEqual(directions, [1] * 8 + [-1] * 14)
        self.assertEqual((first.position, second.position), (core.Position(0, 2), core.Position(0, 4)))
        self.assertEqual((first.normal_move_actions_used, second.normal_move_actions_used), (1, 0))
        self.assertEqual((first.normal_move_steps_used, second.normal_move_steps_used), (2, 0))
        self.assertIsNone(battle.pending_chain)
        self.assertFalse(battle.pending_followup_actions)
        atomic_json(path, dict(moves=record['moves'], directions=directions,
                    final=[first.position.to_dict(), second.position.to_dict()], actual_units=2))
