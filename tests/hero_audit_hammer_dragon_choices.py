"""R203 full-standard choices against same signed thirty-unit manual controls."""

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


class HammerDragonChoices(MirrorCommonAudit):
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
    def square(owner, x, y):
        return dict(type='attack', unit_id=owner.unit_id, cells=[dict(x=x, y=y)])

    @staticmethod
    def move(owner, x, y):
        return dict(type='move', unit_id=owner.unit_id, x=x, y=y)

    @staticmethod
    def evidence(**details):
        atomic_json(Path('outcome.json'), details)

    def standard_smash_hits_three_different_adjacencies_with_one_real_public_die(self):
        owner = create_hero('excel_r203', 1)
        enemy_a, enemy_b, enemy_c, reserve = [create_hero('bard', 2) for _ in range(4)]
        ally = create_hero('bard', 1)
        targets = (enemy_a, enemy_b, enemy_c)
        board = self.board([(owner, 5, 5), (enemy_a, 6, 5), (enemy_b, 4, 5), (enemy_c, 5, 4),
                            (ally, 5, 6), (reserve, 10, 5)], (owner, *targets, reserve))
        owner.current_mana = 0
        owner.cannot_move = True
        for unit in (*targets, ally, reserve):
            unit.current_hp = unit.max_health = 3
            unit.base_stats.defense = 3
            unit.current_mana = 0
        code = 'drsmash'
        hand = self.skill(owner, code)
        ordinary = self.square(owner, 6, 5)
        self.assertEqual(board.build_queued_action(ordinary).target_unit_ids, [enemy_a.unit_id])
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [unit.unit_id for unit in targets])
        self.save_board(board, owner, '三侧实邻敌军。原地免费重锤一次掷三点；普通2×2只可命中一方。')

        def complete(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.assertEqual(source.get_skill(code).mana_cost_for_payload(world, source, action), 0)
            start_log = len(world.logs)
            random.seed(7)
            self.assertEqual(random.Random(7).randint(1, 6), 3)
            self.play(world, action)
            rolls = [item for item in world.logs[start_log:] if 'DRSMASH掷出' in item]
            self.assertEqual(len(rolls), 1, rolls)
            self.assertIn('DRSMASH掷出 3', rolls[0])
            self.assertTrue(all(unit.unit_id not in world.units for unit in targets))
            self.assertEqual((source.current_mana, source.attacks_used, world.get_unit(ally.unit_id).current_hp,
                              world.get_unit(reserve.unit_id).current_hp), (0, 0, 3, 3))
            self.assertEqual(source.get_skill(code).mana_cost_for_payload(world, source, action), 0)
            return dict(kills=[unit.unit_id for unit in targets], actual_die=3, ally_hp=3, both_attacks_remain=True,
                        passed_stationary_qualification=True, periodic_free_still_available=True)

        foil = self.restore()
        self.play(foil, ordinary)
        self.assertEqual([foil.get_unit(unit.unit_id).current_hp for unit in targets], [2, 3, 3])
        expected = complete(board, hand)
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, ordinary_foil=ordinary, standard=picked)
        actual = complete(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, ordinary_foil=ordinary, standard=picked,
                      standard_result=actual)

    def standard_roar_enables_a_real_half_piercing_kill(self):
        owner = create_hero('excel_r203', 1)
        dragons = [create_hero('excel_r' + code, 1) for code in ('204', '205', '154')]
        foe, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (dragons[0], 4, 4), (dragons[1], 4, 6), (dragons[2], 5, 7),
                            (foe, 8, 5), (reserve, 12, 6)], (owner, foe, reserve, *dragons))
        owner.current_mana = foe.current_mana = reserve.current_mana = 0
        foe.current_hp, foe.shields, foe.base_stats.defense = 1, 1, 2
        code = 'hammer_dragon_roar'
        hand, move = self.skill(owner, code), self.move(owner, 6, 5)
        strike = self.square(owner, 7, 5)
        status = '锤星龙吼'
        affected = (owner, *dragons)
        before = {unit.unit_id: (unit.stat('defense'), unit.stat('speed')) for unit in affected}
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, list(before))
        self.assertNotIn(foe.unit_id, board.basic_attack_target_ids_for_payload(owner))
        self.save_board(board, owner, '3名可强化的友方古龙；龙吼后真实走1格使下一次方阵半破魔击破持盾敌人。')

        control = self.restore()
        self.play(control, move)
        self.play(control, strike)
        target = control.get_unit(foe.unit_id)
        self.assertEqual((target.current_hp, target.total_shields()), (1, 0))

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.play(world, action)
            for key, (defense, speed) in before.items():
                unit = world.get_unit(key)
                self.assertTrue(unit.has_status(status))
                self.assertEqual((unit.stat('defense'), unit.stat('speed')), (defense + 2, speed + 2))
            self.assertFalse(world.get_unit(foe.unit_id).has_status(status))
            self.play(world, move)
            declared = world.build_queued_action(strike)
            self.assertTrue(declared.payload.get('half_ignore_shield'))
            self.play(world, strike)
            self.assertNotIn(foe.unit_id, world.units)
            self.assertFalse(source.get_skill(code).can_use(world, source, hand)[0])
            return dict(buffed=sorted(before), defeated=foe.unit_id, true_half_pierce=True,
                        no_roar_control_target_hp=1)

        expected = finish(board, hand)
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, standard=picked)
        actual = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=picked, standard_result=actual)

    def standard_spends_both_area_attacks_on_disjoint_two_target_windows(self):
        owner = create_hero('excel_r203', 1)
        enemies = [create_hero('bard', 2) for _ in range(4)]
        ally, reserve = create_hero('bard', 1), create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (enemies[0], 7, 5), (enemies[1], 7, 6),
                            (enemies[2], 3, 5), (enemies[3], 3, 6), (ally, 6, 4), (reserve, 10, 6)],
                           (owner, *enemies, reserve))
        owner.current_mana = 0
        owner.cannot_move = True
        for unit in (*enemies, ally, reserve):
            unit.current_mana = 0
            unit.base_stats.defense = 4
        for unit in enemies:
            unit.current_hp = 0.25
        right, left = self.square(owner, 6, 5), self.square(owner, 3, 5)
        self.assertEqual(owner.attack_actions_per_turn(), 2)
        self.assertFalse(board.build_queued_action(self.skill(owner, 'drsmash')).target_unit_ids)
        self.assertCountEqual(board.build_queued_action(right).target_unit_ids, [enemy.unit_id for enemy in enemies[:2]])
        self.assertCountEqual(board.build_queued_action(left).target_unit_ids, [enemy.unit_id for enemy in enemies[2:]])
        self.save_board(board, owner, '两组各两名残血敌军都在2格，重锤不波及；两次方阵可选任一先后顺序。')

        def resolve(world, commands=None):
            source = world.get_unit(owner.unit_id)
            friendly = world.get_unit(ally.unit_id)
            friendly_hp = friendly.current_hp
            steps = []
            for index in range(2):
                observed = []
                live = len(world.all_units())
                with prediction_observer(observed.append):
                    picked = commands[index] if commands is not None else self.choose(world)
                self.assertEqual((picked.get('type'), picked.get('unit_id')), ('attack', source.unit_id))
                declaration = world.build_queued_action(picked)
                target_ids = declaration.target_unit_ids
                self.assertEqual(len(target_ids), 2)
                summaries = [row for report in observed for row in report['candidates'] if row['actor'] == source.unit_id]
                candidates = (sum(option['payload']['type'] == 'attack' for option in summaries[-1]['actions'])
                              if summaries else None)
                wall, cpu = perf_counter(), process_time()
                self.play(world, picked)
                elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
                self.assertTrue(all(key not in world.units for key in target_ids))
                self.assertEqual((source.attacks_used, friendly.current_hp), (index + 1, friendly_hp))
                steps.append(dict(choice=picked, units=live, targets=target_ids, candidates=candidates, duration=elapsed))
            self.assertFalse(world.basic_attack_resource_allowed(source, right)[0])
            self.advance(world, source)
            self.assertEqual((source.attack_actions_per_turn(), source.attacks_used), (2, 0))
            return steps

        expected = resolve(board, (right, left))
        trial = self.restore()
        self.evidence(manual=expected)
        actual = resolve(trial)
        self.assertCountEqual([frozenset(step['targets']) for step in actual],
                              [frozenset(step['targets']) for step in expected])
        self.evidence(manual=expected, standard=actual, restored_two_attacks=True)
        first = actual[0]
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=first['units'],
                    seed=self.audit_spec['seed'], candidates=first['candidates'], choice=first['choice'],
                    samples_wall_cpu_ms=[first['duration']], verified_components=['HammerAreaAttack'],
                    selection='第一次真实方阵普攻击破两敌，第二次改选另一组。'))
