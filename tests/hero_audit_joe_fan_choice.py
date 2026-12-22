"""R217 original Fan receipts and full Standard remote square selection."""
from pathlib import Path
from time import perf_counter, process_time

from hero_audit_lucun_wall_choices import LucunChoices, Position, create_hero
from wujiang.tactical.engine.core import Trait
from wujiang.tactical.heroes.common import StatModifierStatus
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class FanDeclaredReceipt(Trait):
    def __init__(self, evader, entrant):
        super().__init__('羽毛扇连锁位移和实际命中的见证')
        self.evader = evader
        self.entrant = entrant
        self.moves = []
        self.hits = []

    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.actor_id != self.owner.unit_id or declared.payload.get('skill_code') != 'joe_feather_fan'
                or response.actor_id != self.evader.unit_id or response.payload.get('action_code') != 'evasion'):
            return
        # Only the replacement is controlled, via the actual movement API.
        move = battle.move_unit(self.entrant, Position(14, 6), via_skill=True, forced=True,
                                triggered_by_reaction=True, max_distance=1)
        self.moves.append(dict(start=move.start.to_dict(), end=move.end.to_dict(), cancelled=move.cancelled,
                               new_occupants=[unit.unit_id for unit in battle.effect_units_at_cells(declared.target_cells)]))

    def on_battle_damage(self, battle, context):
        if context.source is self.owner and 'joe_feather_fan' in context.tags:
            self.hits.append(dict(target=context.target.unit_id, damage=context.actual_damage,
                                  skill=context.is_skill, pierces=context.ignore_shield))


class JoeFanChoice(LucunChoices):
    code = 'joe_feather_fan'
    timed_status = '定向友敌持续攻势'

    @staticmethod
    def square(x, y):
        return [Position(x + dx, y + dy) for dy in range(7) for dx in range(7)]

    def fan(self, source, cells):
        return self.skill(source, self.code, cells=[cell.to_dict() for cell in cells])

    def give_buff(self, unit, amount):
        unit.add_status(StatModifierStatus(self.timed_status, attack_delta=amount, duration=3), source=unit)

    @staticmethod
    def setup_target(unit, *, mana=0, shields=0):
        unit.current_hp = unit.max_health = 8
        unit.current_mana, unit.shields, unit.base_stats.defense = mana, shields, 3

    def fan_does_not_retarget_real_late_entrant_after_original_defender_evades(self):
        outcomes = {}
        for branch in ('skip', 'evade_then_enter'):
            joe = create_hero('excel_r217', 1)
            evader = create_hero('excel_r168', 2)
            stayer, entrant = [create_hero('bard', 2) for _ in range(2)]
            board = self.board([(joe, 6, 6), (evader, 14, 6), (stayer, 11, 6), (entrant, 15, 7)],
                               (joe, evader, stayer, entrant), total=4)
            self.setup_target(evader, mana=0.5)
            self.setup_target(stayer, shields=1)
            self.setup_target(entrant, mana=1)
            for unit in (evader, stayer, entrant):
                self.give_buff(unit, 3)
            watcher = FanDeclaredReceipt(evader, entrant).bind(joe)
            joe.traits.append(watcher)
            cells = self.square(8, 3)
            command = self.fan(joe, cells)
            board.perform_action(command)
            window = board.pending_chain
            self.assertIsNotNone(window)
            original = window.queued_action
            self.assertEqual(window.current_unit_id(), evader.unit_id)
            self.assertIn('evasion', {choice.action_code for choice in window.options_by_unit[evader.unit_id]})
            self.assertCountEqual(original.target_cells, cells)
            self.assertCountEqual(original.target_unit_ids, [evader.unit_id, stayer.unit_id])
            self.assertNotIn(entrant.unit_id, window.options_by_unit)
            if branch == 'skip':
                self.settle(board)
            else:
                self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=15, y=6))
            changed = dict(original_selection=[cell.to_dict() for cell in original.target_cells],
                           original_targets=original.target_unit_ids, moves=watcher.moves, hits=watcher.hits,
                           hp=[unit.current_hp for unit in (evader, stayer, entrant)],
                           remaining_timed_status=[unit.has_status(self.timed_status) for unit in (evader, stayer, entrant)],
                           mana=[unit.current_mana for unit in (evader, stayer, entrant)],
                           protected_stayer_shields=stayer.total_shields())
            outcomes[branch] = changed
            self.evidence(same_remote_area=outcomes, controlled_intervention='已完成真实回避后，以正式强制位移让另一敌军进入原格。')
            self.assertCountEqual(original.target_cells, cells)
            self.assertEqual((stayer.current_hp, stayer.total_shields(), stayer.has_status(self.timed_status)),
                             (8, 0, False))
            self.assertEqual(changed['hp'], [8, 8, 8])
            self.assertEqual(watcher.hits, [])
            if branch == 'skip':
                self.assertFalse(watcher.moves)
                self.assertEqual(changed['remaining_timed_status'], [False, False, True])
            else:
                self.assertEqual((evader.position, entrant.position), (Position(15, 6), Position(14, 6)))
                self.assertEqual(changed['mana'], [0, 0, 1])
                self.assertEqual(changed['remaining_timed_status'], [True, False, True])
                self.assertEqual(len(watcher.moves), 1)
                self.assertFalse(watcher.moves[0]['cancelled'])
                self.assertCountEqual(watcher.moves[0]['new_occupants'], [stayer.unit_id, entrant.unit_id])

    def standard_fan_uses_safe_shifted_square_to_clear_enemy_while_preserving_useful_ally(self):
        joe = create_hero('excel_r217', 1)
        ally = create_hero('bard', 1)
        buffed, second, reserve = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(joe, 8, 8), (ally, 9, 8), (buffed, 14, 8), (second, 13, 9), (reserve, 1, 8)],
                           (joe, buffed, ally, second, reserve), total=30)
        reserve.current_hp, reserve.current_mana = 0.25, 0
        for target in (ally, buffed, second):
            self.setup_target(target, shields=1 if target is buffed else 0)
        joe.current_mana = 0
        self.give_buff(buffed, 5)
        self.give_buff(second, 2)
        self.give_buff(ally, 3)
        board.blocked_cells.update((cell.x, cell.y) for cell in board.cells_within_distance(joe, 4)
                                   if cell not in (joe.position, ally.position))
        self.assertNotIn(buffed.unit_id, board.basic_attack_target_ids_for_payload(joe))
        self.assertFalse(board.reachable_positions(joe, max_distance=joe.normal_move_distance(), use_movement_cost=True))
        good, bad = (self.fan(joe, self.square(x, 4)) for x in (10, 9))
        self.assertCountEqual(board.build_queued_action(good).target_unit_ids, [buffed.unit_id, second.unit_id])
        self.assertCountEqual(board.build_queued_action(bad).target_unit_ids, [ally.unit_id, buffed.unit_id, second.unit_id])
        west = self.fan(joe, self.square(0, 4))
        self.assertEqual(board.build_queued_action(west).target_unit_ids, [reserve.unit_id])
        entry = board.skill_action_entry(joe, joe.get_skill(self.code))
        self.assertLessEqual(ai.score_skill_payload(board, joe, entry, west, ai.difficulty_profile('standard'),
                                                    instant_only=False), 0)
        self.save_board(board, joe, '30单位。西侧残血敌军没有可清除的增益。东侧7×7可清除两敌增益，向西偏一格则会同时清除友军增益。所有选区均无伤害。')

        def settle(world, command):
            source, mate, priority, another = (world.get_unit(unit.unit_id) for unit in (joe, ally, buffed, second))
            self.assertEqual(command.get('skill_code'), self.code)
            declaration = world.build_queued_action(command)
            self.assertIn(priority.position, declaration.target_cells)
            self.play(world, command)
            return dict(friendly_hp=mate.current_hp, friendly_kept_buff=mate.has_status(self.timed_status),
                        enemy_hp=priority.current_hp, enemy_kept_buff=priority.has_status(self.timed_status),
                        enemy_shields=priority.total_shields(), second_hp=another.current_hp,
                        second_kept_buff=another.has_status(self.timed_status),
                        used=source.get_skill(self.code).uses_this_turn, mana=source.current_mana)

        control = settle(self.restore(), bad)
        expected = settle(board, good)
        self.assertEqual(expected, dict(friendly_hp=8, friendly_kept_buff=True, enemy_hp=8,
                                        enemy_kept_buff=False, enemy_shields=0, second_hp=8,
                                        second_kept_buff=False, used=1, mana=0))
        self.assertEqual(control, dict(expected, friendly_kept_buff=False))
        trial = self.restore()
        wall, cpu = perf_counter(), process_time()
        chosen, candidates = self.standard(trial, trial.get_unit(joe.unit_id))
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual_safe=good, safe_result=expected, manual_friendly_fire=bad, friendly_fire_result=control,
                      standard=chosen, candidates=candidates)
        self.assertIsNotNone(chosen)
        actual = settle(trial, chosen)
        self.evidence(manual_safe=good, safe_result=expected, manual_friendly_fire=bad, friendly_fire_result=control,
                      standard=chosen, standard_result=actual, candidates=candidates)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(candidates), verified_components=[self.code], choice=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='完整标准 AI 选择能清除两敌增益且保留友军增益的羽毛扇区域。'))
