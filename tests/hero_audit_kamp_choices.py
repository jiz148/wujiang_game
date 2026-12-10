"""R207 exact 30-unit choices for native lightning paths, blast and seal."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


Position = core.Position


class KampChoices(MirrorCommonAudit):
    def board(self, pieces, order):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for index in range(30 - len(pieces)):
            board.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), 30)
        return board

    @staticmethod
    def choose(board):
        action, _ = ai.choose_turn_bundle_action(board, list(board.current_turn_bundle_units()), 'standard')
        return action

    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(owner, x, y):
        return dict(type='move', unit_id=owner.unit_id, x=x, y=y)

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def compare_active(self, board, hand, settlement, **details):
        expected = settlement(board, hand)
        trial = self.restore()
        observed = []
        with prediction_observer(observed.append):
            chosen = self.choose(trial)
        exact = [row['actions'] for report in observed for row in report['candidates'] if row['actor'] == hand['unit_id']]
        self.evidence(manual=hand, manual_result=expected, standard=chosen,
                      relevant_candidates=exact[-1] if exact else [], **details)
        actual = settlement(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=chosen, standard_result=actual,
                      relevant_candidates=exact[-1] if exact else [], **details)

    def standard_lightning_chain_avoids_a_shielded_dead_end_and_steals_latest_answer_amount(self):
        owner = create_hero('excel_r207', 1)
        first, blocked, second, third, bystander = (create_hero('bard', side) for side in (2, 2, 2, 2, 1))
        board = self.board([(owner, 5, 5), (first, 9, 5), (blocked, 9, 3), (second, 11, 6),
                            (third, 13, 6), (bystander, 5, 8)], (owner, first, blocked, second, third))
        owner.current_mana, owner.cannot_move = 1, True
        first.current_hp, first.max_health, first.current_mana = 6, 8, 3
        blocked.current_hp, blocked.max_health, blocked.current_mana, blocked.shields = 8, 8, 4, 1
        second.current_hp, second.max_health, second.current_mana = 4, 6, 1.25
        third.current_hp, third.max_health, third.current_mana = 5, 8, 1
        bystander.current_hp = bystander.max_health = 8
        bystander.current_mana = 0
        code = 'kamp_chain_lightning'
        good = [first.unit_id, second.unit_id, third.unit_id]
        hand = self.skill(owner, code, target_unit_ids=good)
        shield_route = self.skill(owner, code, target_unit_ids=[first.unit_id, blocked.unit_id])
        self.assertEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id])
        self.assertFalse(owner.get_skill(code).can_use(board, owner, self.skill(
            owner, code, target_unit_ids=[second.unit_id]))[0])
        self.save_board(board, owner, '首目标恰在4格。下一跳可选持盾死路或延伸真三段，后两敌超本体范。余波最后另伤旁观友军1/2。')

        stopped = self.restore()
        self.play(stopped, shield_route)
        remaining = [stopped.get_unit(foe.unit_id) for foe in (second, third)]
        ward = stopped.get_unit(blocked.unit_id)
        self.assertEqual([(u.current_hp, u.current_mana) for u in remaining], [(4, 1.25), (5, 1)])
        self.assertEqual((ward.current_hp, ward.current_mana, ward.total_shields()), (8, 4, 0))

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.assertEqual(action.get('target_unit_ids'), good)
            start_log = len(world.logs)
            self.play(world, action)
            outcomes = [(world.get_unit(foe.unit_id).current_hp, world.get_unit(foe.unit_id).current_mana)
                        for foe in (first, second, third)]
            self.assertEqual((outcomes, source.current_mana), ([(2, 1), (1, 0), (1, 0)], 4.25))
            self.assertEqual(world.get_unit(blocked.unit_id).total_shields(), 1)
            self.assertEqual(world.get_unit(bystander.unit_id).current_hp, 7.5)
            messages = world.logs[start_log:]
            transfers = [index for index, line in enumerate(messages) if '吸取' in line]
            bystander_loss = [index for index, line in enumerate(messages)
                              if f'{bystander.name} 受到 0.5 点伤害' in line]
            self.assertEqual(len(transfers), 3)
            self.assertEqual(len(bystander_loss), 1)
            self.assertLess(max(transfers), bystander_loss[0])
            self.assertFalse(source.get_skill(code).can_use(world, source, hand)[0])
            return dict(ordered_hits=good, hp_mana=outcomes, caster_mana=source.current_mana,
                        remainder_mana_fraction_taken=True, allied_aftershock_damage=0.5)

        self.compare_active(board, hand, finish, real_shield_stopped_short_route=shield_route)

    def standard_blast_hits_three_equal_defense_enemies_that_have_no_direct_target_line(self):
        owner = create_hero('excel_r207', 1)
        foes = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(owner, 5, 5), (foes[0], 9, 4), (foes[1], 9, 6),
                            (foes[2], 10, 4), (foes[3], 14, 8)], (owner, *foes))
        owner.current_mana, owner.cannot_move = 2, True
        for foe in foes[:3]:
            foe.current_hp, foe.current_mana, foe.base_stats.defense = 0.5, 0, 4
        foes[3].current_mana = 0
        basic_targets = set(board.basic_attack_target_ids_for_payload(owner))
        self.assertFalse(basic_targets & {foe.unit_id for foe in foes})
        self.assertFalse(owner.get_skill('kamp_chain_lightning').can_use(board, owner)[0])
        code = 'kamp_lightning_blast'
        hand = self.skill(owner, code, cells=[dict(x=x, y=y) for x in (8, 9, 10) for y in (4, 5, 6)])
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [foe.unit_id for foe in foes[:3]])
        self.save_board(board, owner, '三个守4残血敌，攻4实际每个0.5，三格均不在可直接点选的攻击/闪电链首跳线上。')

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [foe.unit_id for foe in foes[:3]])
            self.play(world, action)
            self.assertTrue(all(foe.unit_id not in world.units for foe in foes[:3]))
            self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn), (0, 1))
            return dict(destroyed=[foe.unit_id for foe in foes[:3]], actual_fee=2, three_equal_defense_damage=0.5)

        self.compare_active(board, hand, finish)

    def standard_seals_a_real_lethal_spell_only_against_kamp_and_blocks_their_reaction(self):
        owner = create_hero('excel_r207', 1)
        foe = create_hero('excel_r164', 2)
        ally, reserve = create_hero('bard', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (foe, 7, 5), (ally, 8, 5), (reserve, 12, 8)],
                           (owner, foe, ally, reserve))
        owner.current_hp, owner.current_mana, owner.cannot_move = 0.25, 0, True
        foe.current_hp = foe.max_health = 8
        foe.current_mana, foe.base_stats.defense, foe.base_stats.attack = 3, 9, 8
        ally.current_hp = ally.max_health = 8
        ally.current_mana = reserve.current_mana = 0
        code = 'kamp_thunder_seal'
        hand = self.skill(owner, code, target_unit_id=foe.unit_id)
        lethal = self.skill(foe, 'pierce', cells=[dict(x=x, y=5) for x in (6, 5)])
        other = self.skill(foe, 'pierce', cells=[dict(x=x, y=5) for x in (8, 9)])
        self.save_board(board, owner, '雷鸣可挡下真实的敌方致命穿刺及敌方回避回应，仍允许其用同一技能攻击其他友军。')

        lost = self.restore()
        self.advance(lost, lost.get_unit(foe.unit_id))
        self.play(lost, lethal)
        self.assertNotIn(owner.unit_id, lost.units)

        def finish(world, command):
            source, attacker, friend = (world.get_unit(unit.unit_id) for unit in (owner, foe, ally))
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('target_unit_id')),
                             ('skill', code, attacker.unit_id))
            wall, cpu = perf_counter(), process_time()
            self.play(world, command)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            status = attacker.get_status('电闪雷鸣封锁')
            self.assertIsNotNone(status)
            self.assertEqual((status.source_id, status.duration, source.current_mana), (source.unit_id, 3, 0))
            self.advance(world, attacker)
            with self.assertRaisesRegex(core.ActionError, '电闪雷鸣'):
                world.perform_action(lethal)
            before = friend.current_hp
            self.play(world, other)
            self.assertEqual((source.current_hp, friend.current_hp, attacker.current_mana), (0.25, before - 1, 1.5))
            self.advance(world, source)
            world.perform_action(self.strike(source, attacker))
            self.assertNotIn('evasion', {item['action_code'] for item in world.reaction_snapshot_for(attacker)['actions']})
            self.settle(world)
            self.assertEqual(source.current_hp, 0.25)
            return dict(sealed=attacker.unit_id, direct_lethal_rejected=True, spell_on_other_ally_landed=True,
                        reactivity_against_kamp_suppressed=True), elapsed

        expected, _ = finish(board, hand)
        trial = self.restore()
        chosen = self.choose(trial)
        prep = None
        if chosen.get('type') == 'attack':
            self.assertEqual((chosen.get('unit_id'), chosen.get('target_unit_id')), (owner.unit_id, foe.unit_id))
            prep = chosen
            self.play(trial, prep)
            self.assertEqual((trial.current_turn_unit().unit_id, trial.get_unit(owner.unit_id).attacks_used),
                             (owner.unit_id, 1))
            chosen = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, uncontrolled_pierce_destroyed_kamp=True,
                      standard_same_turn_prep=prep, standard_seal=chosen)
        actual, elapsed = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, uncontrolled_pierce_destroyed_kamp=True,
                      standard_same_turn_prep=prep, standard_seal=chosen, standard_result=actual)
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=30, seed=self.audit_spec['seed'], choice=chosen,
            samples_wall_cpu_ms=[elapsed], verified_components=['KampThunderSeal'],
            selection='实际雷鸣命中后封锁敌方对坎普的致命穿刺与连锁，仍可穿刺其他受体。'))

    def standard_holds_thunder_seal_when_magic_immune_target_and_a_real_kill_exist(self):
        owner = create_hero('excel_r207', 1)
        ward, weak, reserve = (create_hero(code, 2) for code in ('excel_r088', 'bard', 'bard'))
        board = self.board([(owner, 5, 5), (ward, 5, 1), (weak, 9, 5), (reserve, 14, 8)],
                           (owner, weak, ward, reserve))
        owner.current_mana, owner.cannot_move = 0, True
        ward.current_hp = ward.max_health = 5
        ward.current_mana, weak.current_mana, reserve.current_mana = 0, 0, 0
        ward.base_stats.defense = 10
        ward.physical_immunity = True
        weak.current_hp, weak.base_stats.defense = 0.25, 4
        self.assertTrue(ward.magic_immunity)
        code = 'kamp_thunder_seal'
        bad, hand = self.skill(owner, code, target_unit_id=ward.unit_id), self.strike(owner, weak)
        self.save_board(board, owner, '无效的魔免目标也免于普通攻击；另一条线是唯一真正可由普攻击破的残血敌。')
        attempt = self.restore()
        self.play(attempt, bad)
        self.assertFalse(attempt.get_unit(ward.unit_id).has_status('电闪雷鸣封锁'))
        self.assertEqual(attempt.get_unit(weak.unit_id).current_hp, 0.25)

        def finish(world, command):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((command.get('type'), command.get('target_unit_id')), ('attack', weak.unit_id))
            self.play(world, command)
            self.assertNotIn(weak.unit_id, world.units)
            self.assertEqual(source.get_skill(code).uses_this_battle, 0)
            return dict(killed=weak.unit_id, preserved_thunder_seal=True)

        self.compare_active(board, hand, finish, no_effect_seal=bad)
