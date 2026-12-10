"""R210 same-board full Standard choices on exact-thirty live boards."""

from pathlib import Path
import random
from time import perf_counter, process_time
from unittest.mock import patch

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


Position = core.Position


class TridentChoices(MirrorCommonAudit):
    def board(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for index in range(30 - len(board.all_units())):
            board.add_unit(create_hero('bard', 1), Position(1 + index % 13, 13 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.settle(board)
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), 30)
        return board

    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(owner, x, y):
        return dict(type='move', unit_id=owner.unit_id, x=x, y=y)

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def standard(self, board, owner):
        before = random.getstate(), board.chess_rng.getstate()
        seen = []
        with prediction_observer(seen.append):
            action, chosen = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        self.assertEqual((random.getstate(), board.chess_rng.getstate()), before)
        self.assertIn(chosen, (None, owner))
        candidates = [row['actions'] for record in seen for row in record['candidates'] if row['actor'] == owner.unit_id]
        return action, candidates[-1] if candidates else []

    def compare_active(self, board, owner, hand, settle, **details):
        expected = settle(board, hand)
        trial = self.restore()
        action, candidates = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, manual_result=expected, standard=action, relevant_candidates=candidates, **details)
        actual = settle(trial, action)
        self.evidence(manual=hand, manual_result=expected, standard=action, standard_result=actual,
                      relevant_candidates=candidates, **details)
        self.assertEqual(actual, expected)

    def standard_flame_charge_kills_three_instead_of_an_equivalent_line_that_kills_an_ally(self):
        owner, fragile, witness = [create_hero(code, side) for code, side in
                                   (('excel_r210', 1), ('bard', 1), ('bard', 2))]
        east = [create_hero('bard', 2) for _ in range(3)]
        south = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 6), (fragile, 5, 8), (witness, 12, 6)]
        pieces.extend((unit, 8 + index, 6) for index, unit in enumerate(east))
        pieces.extend((unit, 5, 9 + index) for index, unit in enumerate(south))
        board = self.board(pieces, (owner, *east, *south, witness, fragile))
        owner.current_hp, owner.max_health, owner.current_mana = 2, 8, 2
        fragile.current_hp, fragile.base_stats.defense, fragile.current_mana = 0.5, 4, 0
        witness.current_hp = witness.max_health = 8
        witness.current_mana = 0
        for threat in (*east, *south):
            threat.base_stats.defense, threat.current_hp, threat.current_mana = 4, 0.5, 0
        code = 'flame_charge'
        hand = self.skill(owner, code, direction=dict(dx=1, dy=0))
        harmful = self.skill(owner, code, direction=dict(dx=0, dy=1))
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [unit.unit_id for unit in east])
        self.assertCountEqual(board.build_queued_action(harmful).target_unit_ids,
                              [unit.unit_id for unit in (*south, fragile)])
        self.save_board(board, owner, '正东、正南直线路径真实合法，正东三名敌军与正南三名敌军同守同血。南线另外会死友军，东线安全落第六格。')

        unsafe = self.restore()
        self.play(unsafe, harmful)
        self.assertTrue(all(unit.unit_id not in unsafe.units for unit in (*south, fragile)))
        self.assertEqual(unsafe.get_unit(owner.unit_id).position, Position(5, 12))

        def settle(world, choice):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('unit_id')),
                             ('skill', code, source.unit_id))
            queued = world.build_queued_action(choice)
            self.assertCountEqual(queued.target_unit_ids, [unit.unit_id for unit in east])
            self.assertEqual(queued.target_cells, [Position(x, 6) for x in range(6, 11)])
            self.play(world, choice)
            self.assertTrue(all(unit.unit_id not in world.units for unit in east))
            self.assertTrue(all(unit.unit_id in world.units for unit in south))
            self.assertEqual((source.position, source.current_mana, source.current_hp, source.attacks_used),
                             (Position(11, 6), 1, 2, 0))
            self.assertEqual((world.get_unit(fragile.unit_id).current_hp, world.get_unit(witness.unit_id).current_hp),
                             (0.5, 8))
            return dict(kills=3, safer_direction=True, friendly_hp=0.5, witness_beyond_line_hp=8,
                        sixth_cell=source.position.to_dict(), cost=1, skill_does_not_steal_life=True)

        self.compare_active(board, owner, hand, settle, real_southern_control_kills_ally=harmful)

    def laugh_arena(self):
        owner, enemy = [create_hero(code, side) for code, side in (('excel_r210', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (enemy, 10, 5)], (owner, enemy))
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(owner.position))
        enemy.current_mana, enemy.base_stats.attack = 0, 8
        owner.current_hp, owner.max_health = 0.25, 4
        return board, owner, enemy

    def actual_laugh(self, board, owner, payload, seed):
        random.seed(seed)
        before_log = len(board.logs)
        self.play(board, payload)
        outcomes = [line for line in board.logs[before_log:] if '热血狂笑掷硬币' in line]
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(owner.get_skill('heated_laugh').cooldown_remaining, 2)
        return outcomes[0]

    def standard_uses_heated_laugh_for_large_deficit_and_rng_stays_public_and_unspent_in_planning(self):
        board, owner, enemy = self.laugh_arena()
        owner.current_mana = 0.5
        code = 'heated_laugh'
        hand = self.skill(owner, code)
        self.assertFalse(owner.get_skill('harden').can_use(board, owner)[0])
        self.save_board(board, owner, '仅余0.5魔，真实棋局无法冲锋及付费，标准自由决定后以公开公平硬币补魔。')

        tails = self.restore()
        tail_actor = tails.get_unit(owner.unit_id)
        self.assertIn('反面', self.actual_laugh(tails, tail_actor, hand, 0))
        self.assertEqual(tail_actor.current_mana, 0.5)

        def settle(world, choice):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.assertIn('正面', self.actual_laugh(world, source, choice, 1))
            self.assertEqual((source.current_mana, source.max_mana()), (4, 4))
            self.assertFalse(source.get_skill(code).can_use(world, source, choice)[0])
            threat = world.get_unit(enemy.unit_id)
            self.advance(world, threat)
            self.advance(world, source)
            self.assertEqual(source.get_skill(code).cooldown_remaining, 1)
            self.assertFalse(source.get_skill(code).can_use(world, source, choice)[0])
            self.advance(world, threat)
            self.advance(world, source)
            self.assertEqual(source.get_skill(code).cooldown_remaining, 0)
            self.assertTrue(source.get_skill(code).can_use(world, source, choice)[0])
            self.assertIn('反面', self.actual_laugh(world, source, choice, 0))
            return dict(first_post_choice_coin='heads', actual_mana=4, spent_cooldown=2, no_mana_fee=True,
                        second_real_use_after_two_own_turns=True)

        expected = settle(board, hand)
        trial = self.restore()
        with patch.object(random, 'random', wraps=random.random) as live_draw:
            choice, candidates = self.standard(trial, trial.get_unit(owner.unit_id))
        self.assertEqual(live_draw.call_count, 0)
        actual = settle(trial, choice)
        self.evidence(manual=hand, manual_result=expected, standard=choice, standard_result=actual,
                      relevant_candidates=candidates, separately_real_tails_unchanged=0.5,
                      coin_heads_seed=1, coin_tails_seed=0, planning_live_draws=live_draw.call_count)
        self.assertEqual(actual, expected)

    def standard_saves_near_cap_heated_laugh_for_after_a_real_protection_payment(self):
        board, owner, enemy = self.laugh_arena()
        owner.current_mana = owner.max_mana()
        self.play(board, self.skill(owner, 'harden'))
        owner.gain_mana(0.75)
        self.assertEqual(owner.current_mana, 3.75)
        self.assertFalse(owner.get_skill('harden').can_use(board, owner)[0])
        self.assertFalse(owner.get_skill('flame_charge').can_use(board, owner)[0])
        code = 'heated_laugh'
        ready = self.skill(owner, code)
        hold = {'type': 'end_turn'}
        react = dict(type='chain_react', unit_id=owner.unit_id, action_code='protection',
                     target_unit_ids=[owner.unit_id])
        self.save_board(board, owner, '差0.25即满，硬化已存在，邻域封路。下一敌轮会真的花1魔保护开销，保留狂笑下轮再补。')

        def next_opportunity(world, choice):
            source, threat = [world.get_unit(unit.unit_id) for unit in (owner, enemy)]
            if choice.get('skill_code') == code:
                self.assertIn('正面', self.actual_laugh(world, source, choice, 1))
            else:
                self.play(world, choice)
            if world.current_turn_unit() is not threat:
                self.advance(world, threat)
            self.play(world, self.move(threat, 9, 5))
            world.perform_action(self.strike(threat, source))
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            mana = source.current_mana
            self.play(world, react)
            self.assertEqual((source.current_hp, source.current_mana), (0.25, mana - 1))
            self.advance(world, source)
            before_refill = source.current_mana
            available = source.get_skill(code).can_use(world, source, ready)[0]
            if available:
                self.assertIn('正面', self.actual_laugh(world, source, ready, 1))
            return dict(held_for_next_turn=available, before_refill=before_refill, final_mana=source.current_mana)

        early = next_opportunity(self.restore(), ready)
        self.assertEqual(early, dict(held_for_next_turn=False, before_refill=3, final_mana=3))
        expected = next_opportunity(board, hold)
        self.assertEqual(expected, dict(held_for_next_turn=True, before_refill=2.75, final_mana=4))
        trial = self.restore()
        choice, candidates = self.standard(trial, trial.get_unit(owner.unit_id))
        actual = next_opportunity(trial, choice)
        self.evidence(manual=hold, manual_result=expected, premature=ready, premature_result=early,
                      standard=choice, standard_result=actual, relevant_candidates=candidates, public_seed=1)
        self.assertEqual(actual, expected)

    def standard_twice_uses_wide_attack_then_real_target_turn_gives_quarter_pursuit(self):
        owner, safe = [create_hero(code, side) for code, side in (('excel_r210', 1), ('bard', 1))]
        first, shielded, third = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(owner, 5, 5), (first, 7, 5), (shielded, 6, 7), (third, 7, 7), (safe, 5, 8)],
                           (owner, first, shielded, third, safe))
        owner.current_hp, owner.max_health, owner.current_mana = 1, 8, 0.75
        owner.cannot_move = True
        safe.current_hp = safe.max_health = 8
        for foe in (first, shielded, third):
            foe.current_hp = foe.max_health = 8
            foe.base_stats.defense, foe.current_mana = 4, 0
        shielded.shields = 2
        third.magic_immunity = True
        hand = self.strike(owner, first)
        ids = [foe.unit_id for foe in (first, shielded, third)]
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, ids)
        self.save_board(board, owner, '三敌均在5×5外缘。两次实攻吸血，双盾敌只掉盾仍被二次选中。受体轮末各追最大血量1/4。')

        standard_data = {}

        def finish(world, *, automatic):
            source, a, b, c, ally = [world.get_unit(unit.unit_id) for unit in (owner, first, shielded, third, safe)]
            for index in range(2):
                choice, candidates = self.standard(world, source) if automatic else (hand, [])
                if automatic:
                    standard_data[f'attack_{index + 1}'] = choice
                    standard_data[f'attack_{index + 1}_candidates'] = candidates
                    self.evidence(**standard_data)
                self.assertEqual((choice.get('type'), choice.get('unit_id')), ('attack', source.unit_id))
                self.assertCountEqual(world.build_queued_action(choice).target_unit_ids, ids)
                if index == 1 and automatic:
                    wall, cpu = perf_counter(), process_time()
                self.play(world, choice)
                if index == 1 and automatic:
                    standard_data['wide_attack_sample'] = [(perf_counter() - wall) * 1000,
                                                           (process_time() - cpu) * 1000]
                count = index + 1
                self.assertEqual((source.attacks_used, source.current_hp, a.current_hp, b.current_hp,
                                  b.total_shields(), c.current_hp, ally.current_hp),
                                 (count, 1 + 0.5 * count, 8 - 0.5 * count, 8, 2 - count, 8 - 0.5 * count, 8))
                for foe in (a, b, c):
                    self.assertEqual(foe.get_status('杏村追击记号').count, count)
                self.assertIsNone(ally.get_status('杏村追击记号'))
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            self.advance(world, a)
            self.assertEqual((a.current_hp, b.current_hp, c.current_hp), (7, 8, 7))
            self.play(world, self.move(a, 8, 5))
            self.play(world, {'type': 'end_turn'})
            self.assertEqual((a.current_hp, b.current_hp, c.current_hp), (6.75, 8, 7))
            self.assertIsNone(a.get_status('杏村追击记号'))
            self.assertIs(world.current_turn_unit(), b)
            self.play(world, self.move(b, 6, 8))
            if automatic:
                wall, cpu = perf_counter(), process_time()
            self.play(world, {'type': 'end_turn'})
            if automatic:
                standard_data['pursuit_sample'] = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((a.current_hp, b.current_hp, c.current_hp), (6.75, 7.75, 7))
            self.assertIsNone(b.get_status('杏村追击记号'))
            self.assertIs(world.current_turn_unit(), c)
            self.play(world, self.move(c, 8, 7))
            self.play(world, {'type': 'end_turn'})
            self.assertEqual((c.current_hp, source.current_hp), (6.75, 2))
            self.assertIsNone(c.get_status('杏村追击记号'))
            return dict(hp_after_two_attacks=2, enemy_hp_after_own_turn_ends=[6.75, 7.75, 6.75],
                        unhurt_with_shields_but_tracked=True, magic_immunity_did_not_stop_quarter=True,
                        third_attack_denied=True, delayed_loss_did_not_heal_owner=True)

        expected = finish(board, automatic=False)
        actual = finish(self.restore(), automatic=True)
        self.evidence(manual_result=expected, standard_result=actual, **standard_data)
        self.assertEqual(actual, expected)
        attack_rows = standard_data['attack_2_candidates']
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(board.all_units()),
                    seed=self.audit_spec['seed'], candidates=sum(row['payload'].get('type') == 'attack' for row in attack_rows),
                    choice=standard_data['attack_2'], samples_wall_cpu_ms=[standard_data['wide_attack_sample']],
                    verified_components=['AttackCountTrait', 'AttackLifeStealTrait', 'TridentWideAttackTrait',
                                         'TridentPursuitTrait', 'TridentPursuitMark'],
                    pursuit_settlement_wall_cpu_ms=standard_data['pursuit_sample'],
                    selection='第二次真普攻的范围、次数、吸血和追击标记；实际受体轮末追击另外计时'))
