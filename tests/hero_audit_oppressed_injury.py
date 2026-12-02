"""The hurt-trigger countdown, actual counters and per-cell defeat for R171."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.oppressed_people import CellularPeopleTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OppressedInjuryAudit(MirrorCommonAudit):
    @staticmethod
    def attack(source, target, cell, **extra):
        return dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id,
                    **cell.to_dict(), **extra)

    def only_the_next_owner_turn_increases_real_damage_and_can_rearm(self):
        actor, first, second, right, left = [create_hero(code, side) for code, side in (
            ('excel_r171', 1), ('bard', 2), ('bard', 2), ('fire_funeral', 2), ('fire_funeral', 2))]
        first.base_attack_actions_per_turn = 2
        for attacker in (first, second, right, left):
            attacker.base_stats.attack = 2
            attacker.current_mana = 0
        board = self.make_board([(actor, 5, 5), (first, 5, 8), (second, 6, 2), (right, 8, 5), (left, 4, 5)],
                                (actor, first, second, right, left))
        body = next(item for item in actor.traits if isinstance(item, CellularPeopleTrait))
        left_cell, middle, right_cell = [core.Position(x, 5) for x in (5, 6, 7)]
        body.add_cell(middle)
        body.add_cell(right_cell)
        marker = '受伤后易伤'
        self.advance(board, first)
        actor.shields = 1
        open_attack = self.attack(first, actor, left_cell)
        self.play(board, open_attack)
        self.assertEqual((actor.current_hp, actor.total_shields()), (3, 0))
        self.assertIsNone(actor.get_status(marker))
        self.play(board, open_attack)
        status = actor.get_status(marker)
        self.assertEqual((actor.current_hp, status.pending, status.active), (2.75, True, False))
        self.advance(board, second)
        self.play(board, self.attack(second, actor, middle))
        self.assertEqual((actor.current_hp, body.cell_hp[body.offset_for(middle)], status.active), (2.5, 0.75, False))
        self.advance(board, actor)
        self.assertEqual((status.pending, status.active), (False, True))

        for target, origin, expected in ((right, right_cell, 1.5), (left, left_cell, 0.75)):
            attack = self.attack(actor, target, target.position, cell_origin_offset=list(body.offset_for(origin)))
            board.perform_action(attack)
            self.assertEqual(board.pending_chain.current_unit_id(), target.unit_id)
            self.assertIn('counter', {option.action_code for option in board.pending_chain.options_by_unit[target.unit_id]})
            counter = dict(type='chain_react', unit_id=target.unit_id, action_code='counter')
            wall, cpu = perf_counter(), process_time()
            self.play(board, counter)
            if origin == right_cell:
                sampled_counter = counter
                sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertNotIn(origin, board.unit_cells(actor))
            self.assertEqual(target.current_hp, 1)
            self.assertEqual((actor.current_hp, status.pending, status.active), (expected, True, True))
        self.assertEqual(board.unit_cells(actor), [middle])
        self.advance(board, second)
        self.assertEqual((status.pending, status.active), (True, False))
        self.play(board, self.attack(second, actor, middle))
        self.assertEqual(actor.current_hp, 0.5)
        self.advance(board, actor)
        self.assertEqual((status.pending, status.active), (False, True))
        self.advance(board, second)
        self.assertIsNone(actor.get_status(marker))
        self.play(board, self.attack(second, actor, middle))
        self.assertEqual(actor.current_hp, 0.25)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=1, choice=sampled_counter,
                    verified_components=['OppressedInjuryTrait', 'OppressedVulnerabilityStatus'],
                    samples_wall_cpu_ms=[sample], selection='真实反击触发已生效的易伤并登记下一个本人回合'))
        atomic_json(Path('outcome.json'), dict(first_damage=0.25, body_after_two_counters=[middle.to_dict()],
                    before_owner_health=2.5, after_counters_health=0.75, outside_window_damage=0.25,
                    marker_expired=True, final_hp=actor.current_hp))
