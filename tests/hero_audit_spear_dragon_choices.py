"""R204 free full-standard DRDUSH and Dragon Rage versus real same-board controls."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


Position = core.Position


class SpearDragonChoices(MirrorCommonAudit):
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

    def rush_path(self, board, action, *, face, manual=None, check_window=None, decision_samples=None):
        actor = board.get_unit(action['unit_id'])
        seed = next(value for value in range(64) if random.Random(value).randint(1, 6) == face)
        start_log = len(board.logs)
        random.seed(seed)
        board.perform_action(action)
        selected = []
        for index in range(face):
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['action_name']),
                             ('required_placement', f'DRDUSH第{index + 1}/{face}步'))
            if manual is None:
                wall, cpu = perf_counter(), process_time()
                command = ai.choose_damage_choice_action(board)
                if decision_samples is not None:
                    decision_samples.append(dict(step=index + 1, actual_units=len(board.all_units()),
                        candidate_count=len(prompt['options']), wall_ms=(perf_counter() - wall) * 1000,
                        cpu_ms=(process_time() - cpu) * 1000, chosen=command))
            else:
                desired = manual[index] if manual else prompt['options'][0]
                command = dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id=desired)
            picked = command.get('target_unit_id')
            self.assertIn(picked, prompt['options'])
            selected.append(picked)
            board.perform_action(command)
        self.assertIsNone(board.pending_damage_choice)
        if check_window is not None:
            self.assertIsNotNone(board.pending_chain)
            follow = board.pending_chain.queued_action
            self.assertEqual((follow.action_type, follow.payload.get('effect_code')), ('skill_effect', 'drdush_damage'))
            self.assertIn(check_window, follow.target_unit_ids)
            self.assertEqual(len(follow.target_unit_ids), len(set(follow.target_unit_ids)))
        self.settle(board)
        rolls = [line for line in board.logs[start_log:] if 'DRDUSH掷出' in line]
        self.assertEqual(len(rolls), 1, rolls)
        self.assertIn(f'DRDUSH掷出 {face}', rolls[0])
        return selected

    def standard_rush_rolls_once_chooses_two_steps_and_hurts_each_new_enemy_only_once(self):
        owner = create_hero('excel_r204', 1)
        durable = create_hero('excel_r203', 2)
        north, south, reserve = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 5, 5), (durable, 7, 4), (north, 7, 3), (south, 7, 6), (reserve, 12, 5)]
        board = self.board(pieces, (owner, durable, north, south, reserve))
        board.blocked_cells.add((6, 6))
        owner.current_mana = 0
        durable.current_hp = durable.max_health = 3
        durable.current_mana = 1
        for foe in (durable, north, south):
            foe.base_stats.defense = 4
        for foe in (north, south):
            foe.current_hp, foe.current_mana = 0.25, 0
        reserve.current_mana = 0
        hand = self.skill(owner, 'drdush')
        self.assertEqual(owner.get_skill('drdush')._free_kind(board, owner), 'stationary')
        attack_targets = (board.get_unit(target) for target in board.basic_attack_target_ids_for_payload(owner))
        self.assertFalse(any(target.player_id != owner.player_id for target in attack_targets))
        self.save_board(board, owner, '公开骰点2。第一步任选能擦过两敌的格，第二步可新增第三敌或重复擦过原目标。')

        foil = self.restore()
        repeated = self.rush_path(foil, hand, face=2, manual=['6,5', '7,5'], check_window=durable.unit_id)
        self.assertEqual(foil.get_unit(durable.unit_id).current_hp, 2.75)
        self.assertIn(north.unit_id, foil.units)
        self.assertNotIn(south.unit_id, foil.units)

        decision_samples = []

        def finish(world, command, manual):
            source, persistent = world.get_unit(owner.unit_id), world.get_unit(durable.unit_id)
            skill = source.get_skill('drdush')
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', 'drdush', source.unit_id))
            free_before = skill.last_periodic_free_turn
            route = self.rush_path(world, command, face=2, manual=manual, check_window=durable.unit_id,
                                   decision_samples=decision_samples if manual is None else None)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (north, south)))
            self.assertEqual((persistent.current_hp, source.current_mana, source.moved_this_turn,
                              source.normal_move_actions_used, skill.last_periodic_free_turn), (2.75, 0, True, 0, free_before))
            self.assertEqual(skill._free_kind(world, source), 'periodic')
            self.rush_path(world, hand, face=1, manual=[])
            self.assertEqual((source.current_mana, skill.last_periodic_free_turn), (0, skill.owner_turns_started))
            self.assertFalse(skill.can_use(world, source, hand)[0])
            self.assertEqual(skill.mana_cost_for_payload(world, source, hand), 1.5)
            source.gain_mana(1.5)
            self.rush_path(world, hand, face=1, manual=[])
            self.assertEqual((source.current_mana, skill.uses_this_turn), (0, 3))
            result = dict(kills=sorted([north.unit_id, south.unit_id]), durable_hp_after_first_rush=2.75,
                          two_independent_free_uses=True, next_actual_fee=1.5, normal_move_unspent=True)
            return result, route

        expected, hand_route = finish(board, hand, ['6,5', '6,4'])
        trial = self.restore()
        chosen = self.choose(trial)
        self.evidence(manual=hand, manual_route=hand_route, manual_result=expected, repeat_foil=repeated, standard=chosen)
        actual, chosen_route = finish(trial, chosen, None)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_route=hand_route, manual_result=expected, repeat_foil=repeated,
                      standard=chosen, standard_route=chosen_route, standard_result=actual)
        atomic_json(Path('route-timing.json'), dict(requested_units=30, rolled=2, seed=1, samples=decision_samples))

    def standard_rage_protects_from_real_skill_and_strengthens_the_next_ordinary_hit(self):
        owner = create_hero('excel_r204', 1)
        dragons = [create_hero('excel_r' + code, 1) for code in ('203', '205', '154')]
        attacker = create_hero('excel_r201', 2)
        pieces = [(owner, 5, 5), (dragons[0], 4, 4), (dragons[1], 4, 6), (dragons[2], 5, 7), (attacker, 7, 5)]
        board = self.board(pieces, (owner, attacker, *dragons))
        owner.current_hp, owner.current_mana = 0.25, 0
        attacker.current_hp = attacker.max_health = 2
        attacker.base_stats.defense, attacker.base_stats.attack, attacker.current_mana = 4, 6, 1.5
        rage = self.skill(owner, 'spear_dragon_rage')
        incoming = self.skill(attacker, 'pierce', cells=[dict(x=x, y=5) for x in (6, 5)])
        targets = {unit.unit_id: (unit.stat('attack'), unit.stat('speed')) for unit in (owner, *dragons)}
        self.assertCountEqual(board.build_queued_action(rage).target_unit_ids, list(targets))
        self.save_board(board, owner, '三个友方古龙都可强化；真实敌方穿刺原会致命，龙怒使其无效，并把后续普攻伤害从1/4变成1。')

        doomed = self.restore()
        self.advance(doomed, doomed.get_unit(attacker.unit_id))
        self.play(doomed, incoming)
        self.assertNotIn(owner.unit_id, doomed.units)

        ordinary = self.restore()
        self.play(ordinary, self.move(owner, 6, 5))
        self.play(ordinary, self.strike(owner, attacker))
        self.assertEqual(ordinary.get_unit(attacker.unit_id).current_hp, 1.75)

        def finish(world, action):
            source, foe = world.get_unit(owner.unit_id), world.get_unit(attacker.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, 'spear_dragon_rage'))
            self.play(world, action)
            for key, (attack, speed) in targets.items():
                unit = world.get_unit(key)
                self.assertEqual((unit.stat('attack'), unit.stat('speed'), unit.magic_immunity),
                                 (attack + 2, speed + 2, True))
            self.advance(world, foe)
            self.play(world, incoming)
            self.assertEqual((source.current_hp, foe.current_mana), (0.25, 0))
            self.advance(world, source)
            self.play(world, self.move(source, 6, 5))
            self.play(world, self.strike(source, foe))
            self.assertEqual(foe.current_hp, 1)
            self.assertFalse(source.get_skill('spear_dragon_rage').can_use(world, source, rage)[0])
            return dict(immune_life_preserved=0.25, actual_basic_damage=1, buffed=sorted(targets))

        expected = finish(board, rage)
        trial = self.restore()
        chosen = self.choose(trial)
        self.evidence(manual=rage, manual_result=expected, base_basic_damage=0.25, unbuffed_defeat=True, standard=chosen)
        actual = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=rage, manual_result=expected, base_basic_damage=0.25, unbuffed_defeat=True,
                      standard=chosen, standard_result=actual)

    def standard_holds_rage_that_would_strengthen_both_enemy_dragons(self):
        owner = create_hero('excel_r204', 1)
        dragons = [create_hero('excel_r' + code, 2) for code in ('203', '205')]
        bard = create_hero('bard', 2)
        pieces = [(owner, 5, 5), (dragons[0], 7, 4), (dragons[1], 7, 6), (bard, 4, 5)]
        board = self.board(pieces, (owner, bard, *dragons))
        owner.current_mana = 0
        owner.cannot_move = True
        for enemy in dragons:
            enemy.current_hp = enemy.max_health = 6
            enemy.current_mana = 0
            enemy.base_stats.defense = 7
        bard.current_hp, bard.current_mana, bard.base_stats.defense = 0.25, 0, 4
        code, status = 'spear_dragon_rage', '矛星龙怒'
        rage, hand = self.skill(owner, code), self.strike(owner, bard)
        self.assertCountEqual(board.build_queued_action(rage).target_unit_ids,
                              [owner.unit_id, *(unit.unit_id for unit in dragons)])
        self.save_board(board, owner, '龙怒仅会强化本人和两名敌方古龙；普攻可在不帮敌人的情况下实际击破残血吟游诗人。')

        wrong = self.restore()
        self.play(wrong, rage)
        for enemy in dragons:
            target = wrong.get_unit(enemy.unit_id)
            self.assertTrue(target.has_status(status))
            self.assertTrue(target.magic_immunity)
        self.assertEqual(wrong.get_unit(bard.unit_id).current_hp, 0.25)

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id')), ('attack', source.unit_id))
            self.play(world, action)
            self.assertNotIn(bard.unit_id, world.units)
            self.assertEqual(source.get_skill(code).uses_this_battle, 0)
            self.assertTrue(all(not world.get_unit(enemy.unit_id).has_status(status) for enemy in dragons))
            return dict(defeated=bard.unit_id, no_enemy_buffs=True, retained_ultimate=True)

        expected = finish(board, hand)
        trial = self.restore()
        chosen = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, mistaken_rage=rage,
                      actually_buffed_enemies=[unit.unit_id for unit in dragons], standard=chosen)
        actual = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, mistaken_rage=rage,
                      actually_buffed_enemies=[unit.unit_id for unit in dragons], standard=chosen, standard_result=actual)
