"""R216 real public Frost roll phases and native front declaration receipts."""
from pathlib import Path
import random
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import Battle, Position, Trait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FrostFrontEntry(Trait):
    def __init__(self, evader, entrant):
        super().__init__('寒风寒刺原受体现场见证')
        self.evader = evader
        self.entrant = entrant
        self.move = None

    def on_chain_reaction_resolved(self, battle, declared, response):
        if (declared.actor_id != self.owner.unit_id or response.actor_id != self.evader.unit_id
                or response.payload.get('action_code') != 'evasion'):
            return
        context = battle.move_unit(self.entrant, Position(9, 4), via_skill=True, forced=True,
                                   triggered_by_reaction=True, max_distance=1)
        self.move = dict(start=context.start.to_dict(), end=context.end.to_dict(), cancelled=context.cancelled)


class FrostDragonEdges(MirrorCommonAudit):
    def board(self, *pieces, total=None):
        source = create_hero('excel_r216', 1)
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = Battle(width=16, height=14)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        board.add_unit(source, Position(4, 4))
        for unit, xy in pieces:
            board.add_unit(unit, Position(*xy))
        if total:
            for index in range(total - len(board.all_units())):
                board.add_unit(create_hero('bard', 1), Position(index % 16, 12 + index // 16))
        board.configure_turn_order([source.unit_id, *(unit.unit_id for unit, _ in pieces)])
        board.start_battle()
        for unit in (source, *(unit for unit, _ in pieces)):
            unit.current_hp = unit.max_health = 8
            unit.current_mana = 0
        self.assertIs(board.current_turn_unit(), source)
        return board, source

    @staticmethod
    def evidence(**record):
        atomic_json(Path('outcome.json'), record)

    @staticmethod
    def frost_logs(board, start):
        return [line for line in board.logs[start:] if '青冰白玉龙寒霜免伤' in line]

    def frost_public_roll_timing_for_skipped_and_shielded_same_attack(self):
        label = '青冰白玉龙寒霜免伤'
        rows = {}
        for branch, seed in (('blocked_by_chance', 4), ('chance_failed', 1), ('protected_no_hp_check', 4)):
            attacker = create_hero('bard', 2)
            board, dragon = self.board((attacker, (7, 4)), total=30)
            self.assertCountEqual(board.unit_cells(dragon), [Position(x, y) for y in (4, 5) for x in (4, 5)])
            self.play(board, self.skill(dragon, 'frost_weather'))
            self.assertTrue(board.has_weather('寒霜'))
            self.assertEqual((dragon.current_mana, dragon.stat('speed')), (0, 4))
            self.play(board, {'type': 'end_turn'})
            self.assertIs(board.current_turn_unit(), attacker)
            attacker.base_stats.attack = 4
            dragon.current_mana = 1
            command = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=dragon.unit_id, x=5, y=4)
            phase = 'declaration'
            rolls = []
            real_roll = Battle.roll_chance

            def witness(world, probability, **details):
                if world is not board or details.get('action_name') != label:
                    return real_roll(world, probability, **details)
                predicted = random.Random()
                predicted.setstate(random.getstate())
                actual_uniform = predicted.random()
                before_hp = dragon.current_hp
                result = real_roll(world, probability, **details)
                # The deterministic declaration forecast can abort rather than
                # return a roll. Only successful, actually sampled calls count.
                rolls.append(dict(phase=phase, probability=probability, outcome=result,
                                  beneficiary=details.get('beneficiary_player_id'),
                                  hp_before_roll=before_hp, actual_uniform=actual_uniform,
                                  exactly_one_draw=random.getstate() == predicted.getstate()))
                return result

            stable_log = len(board.logs)
            random.seed(seed)
            rng_before = random.getstate()
            with patch.object(Battle, 'roll_chance', witness):
                board.perform_action(command)
                pending = board.pending_chain
                self.assertIsNotNone(pending)
                self.assertEqual(pending.current_unit_id(), dragon.unit_id)
                self.assertIn('protection', {option.action_code for option in pending.options_by_unit[dragon.unit_id]})
                phase_after_declaration = dict(
                    frost_roll_count=len(rolls), frost_public_events=self.frost_logs(board, stable_log),
                    defender_hp=dragon.current_hp, other_rng_advanced=random.getstate() != rng_before,
                )
                phase = 'settlement'
                start_wall, start_cpu = perf_counter(), process_time()
                if branch == 'protected_no_hp_check':
                    self.play(board, dict(type='chain_react', unit_id=dragon.unit_id, action_code='protection',
                                          target_unit_id=dragon.unit_id))
                else:
                    self.settle(board)
                elapsed = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
            revealed = self.frost_logs(board, stable_log)
            row = dict(seed=seed, declaration=phase_after_declaration, after_settlement=revealed,
                       real_frost_rolls=rolls, hp=dragon.current_hp, shields=dragon.total_shields(),
                       mana=dragon.current_mana, command=command)
            rows[branch] = row
            self.evidence(branches=rows, exact_response='问卷F349=a：每次单位声明攻击/主动技能时后端随机，结果公开进日志。',
                          observation_scope='同种普通攻击在同一棋局分别跳过连锁或实际付费保护。',
                          rng_other_source='连锁候选排序可先抽样；这里按名称只观察实际寒霜免伤调用。')
            self.assertEqual((phase_after_declaration['frost_roll_count'],
                              phase_after_declaration['frost_public_events'],
                              phase_after_declaration['defender_hp']), (0, [], 8))
            if branch == 'protected_no_hp_check':
                self.assertEqual((dragon.current_hp, dragon.total_shields(), dragon.current_mana), (8, 1, 0))
                self.assertFalse(rolls)
                self.assertFalse(revealed)
            else:
                self.assertEqual(len(rolls), 1)
                roll = rolls[0]
                self.assertEqual((roll['phase'], roll['beneficiary'], roll['hp_before_roll']),
                                 ('settlement', dragon.player_id, 8))
                self.assertAlmostEqual(roll['probability'], 1 / 3)
                self.assertTrue(roll['exactly_one_draw'])
                successful = branch == 'blocked_by_chance'
                self.assertEqual((roll['outcome'], roll['actual_uniform'] < 1 / 3), (successful, successful))
                self.assertEqual(dragon.current_hp, 8 if successful else 7.5)
                self.assertTrue(any(('完全格挡' if successful else '未格挡') in line for line in revealed))
                if successful:
                    atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                                verified_components=['FrostDragonWeatherTrait'], seed=seed, choice=command,
                                samples_wall_cpu_ms=[elapsed], selection='真实连锁跳过后，寒霜龙体公开成功挡住实际普攻。'))

    def frost_checks_both_segments_of_a_real_wind_attack_and_clear_weather_checks_neither(self):
        records = {}
        for cold in (False, True):
            attacker = create_hero('excel_r214', 2)
            board, dragon = self.board((attacker, (10, 4)))
            if cold:
                self.play(board, self.skill(dragon, 'frost_weather'))
            self.play(board, dict(type='end_turn'))
            self.assertIs(board.current_turn_unit(), attacker)
            attacker.current_mana = 5
            events = []
            roll = Battle.roll_chance

            def observe(world, probability, **details):
                result = roll(world, probability, **details)
                if world is board and details.get('action_name') == '青冰白玉龙寒霜免伤':
                    events.append((probability, result))
                return result

            random.seed(1)
            with patch.object(Battle, 'roll_chance', observe):
                self.play(board, self.skill(attacker, 'wind_demon_cut', x=6, y=4))
            self.assertEqual(attacker.position, Position(6, 4))
            self.assertEqual(len(events), 2 if cold else 0)
            for probability, _ in events:
                self.assertAlmostEqual(probability, 1 / 3)
            expected_hits = 2 - sum(blocked for _, blocked in events)
            self.assertEqual(dragon.current_hp, 8 - 0.5 * expected_hits)
            records['frost' if cold else 'clear'] = dict(actual_hp=dragon.current_hp, actual_frost_rolls=events,
                                                           public_frost_results=self.frost_logs(board, 0))
        self.evidence(actual_wind_both_segments=records)

    def front_gale_and_thorn_each_keep_original_receipts_and_one_reaction_window(self):
        outcomes = {}
        for code in ('frost_gale', 'ice_thorn'):
            evader, stayer = [create_hero('excel_r168', 2) for _ in range(2)]
            entrant = create_hero('bard', 2)
            board, dragon = self.board((evader, (9, 4)), (stayer, (7, 4)), (entrant, (10, 5)))
            self.assertCountEqual(board.unit_cells(dragon), [Position(x, y) for y in (4, 5) for x in (4, 5)])
            evader.current_mana, stayer.current_mana, entrant.current_mana = 0.5, 2, 2
            watch = FrostFrontEntry(evader, entrant).bind(dragon)
            dragon.traits.append(watch)
            if code == 'frost_gale':
                area = [Position(x, y) for y in range(3, 7) for x in range(6, 10)]
            else:
                area = [Position(x, 4) for x in range(6, 12)]
            command = self.skill(dragon, code, cells=[cell.to_dict() for cell in area])
            board.perform_action(command)
            self.assertIsNotNone(board.pending_chain)
            first = board.pending_chain.queued_action
            windows = []
            seen = []
            responded = False
            for _ in range(12):
                window = board.pending_chain
                if window is None:
                    break
                action = window.queued_action
                if all(action is not old for old in seen):
                    seen.append(action)
                    windows.append(dict(stage=action.action_type, targets=list(action.target_unit_ids),
                                        cells=[cell.to_dict() for cell in action.target_cells],
                                        reactor_ids=list(window.options_by_unit)))
                reactor = window.current_unit_id()
                if reactor == evader.unit_id and not responded:
                    self.assertIn('evasion', {option.action_code for option in window.options_by_unit[reactor]})
                    board.perform_action(dict(type='chain_react', unit_id=reactor, action_code='evasion', x=10, y=3))
                    responded = True
                else:
                    board.perform_action({'type': 'chain_skip'})
            mana = [unit.current_mana for unit in (evader, stayer, entrant)]
            gale_statuses = [sum(status.name == '冰霜狂风' for status in unit.statuses)
                             for unit in (evader, stayer, entrant)]
            row = dict(command=command, first_targets=list(first.target_unit_ids),
                       first_cells=[cell.to_dict() for cell in first.target_cells], windows=windows,
                       real_evasion=responded, late_entry=watch.move, mana=mana, gale_statuses=gale_statuses)
            outcomes[code] = row
            self.evidence(contrasts=outcomes, controlled_intervention='真实回避后用正式强制位移把另一敌军送入旧格。')
            self.assertTrue(responded)
            self.assertIsNone(board.pending_chain)
            self.assertEqual((evader.position, entrant.position), (Position(10, 3), Position(9, 4)))
            self.assertEqual(watch.move, dict(start={'x': 10, 'y': 5}, end={'x': 9, 'y': 4}, cancelled=False))
            self.assertCountEqual(first.target_cells, area)
            self.assertCountEqual(first.target_unit_ids, [evader.unit_id, stayer.unit_id])
            self.assertNotIn(entrant.unit_id, windows[0]['reactor_ids'])
            self.assertEqual(len(windows), 1)
            self.assertEqual(mana, [0, 2, 2] if code == 'frost_gale' else [0, 0, 2])
            self.assertEqual(gale_statuses, [0, 1, 0] if code == 'frost_gale' else [0, 0, 0])
