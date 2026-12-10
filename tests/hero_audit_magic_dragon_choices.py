"""R205 signed actual dice placements, taunted AI, and both directions of Dragon Mark."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.magic_dragon import DragonPlush, DragonPlushAura
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


Position = core.Position


class MagicDragonChoices(MirrorCommonAudit):
    def board(self, pieces, order, *, initial_units=30):
        seed = self.audit_spec['seed']
        random.seed(seed)
        board = core.Battle(width=16, height=16)
        board.fast_ai_simulation = False
        board.record_live_visual_events = False
        board.chess_rng = random.Random(seed)
        for unit, x, y in pieces:
            board.add_unit(unit, Position(x, y))
        for index in range(initial_units - len(pieces)):
            board.add_unit(create_hero('bard', 1), Position(1 + index % 13, 12 + index // 13))
        board.configure_turn_order([unit.unit_id for unit in order])
        board.start_battle()
        self.assertIs(board.current_turn_unit(), order[0])
        self.assertEqual(len(board.all_units()), initial_units)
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

    def cast_plush(self, board, action, *, face, manual=None):
        owner = board.get_unit(action['unit_id'])
        before = {unit.unit_id for unit in board.all_units()}
        log_start = len(board.logs)
        seed = next(value for value in range(64) if random.Random(value).randint(1, 6) == face)
        random.seed(seed)
        board.perform_action(action)
        selected = []
        for index in range(face):
            prompt = board.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], prompt['unit_id'], prompt['action_name']),
                             ('required_placement', owner.unit_id, 'DRPLUSH选择绒偶落格'))
            if manual is None:
                command = ai.choose_damage_choice_action(board)
            else:
                command = dict(type='damage_choice', unit_id=owner.unit_id, target_unit_id=manual[index])
            cell = command.get('target_unit_id')
            self.assertIn(cell, prompt['options'])
            self.assertNotIn(cell, selected)
            selected.append(cell)
            board.perform_action(command)
        self.assertIsNone(board.pending_damage_choice)
        self.settle(board)
        logs = [line for line in board.logs[log_start:] if 'DRPLUSH掷出' in line]
        self.assertEqual(len(logs), 1, logs)
        self.assertIn(f'DRPLUSH掷出 {face}', logs[0])
        spawned = [unit for unit in board.all_units() if unit.unit_id not in before]
        self.assertEqual(len(spawned), face)
        self.assertTrue(all(isinstance(unit, DragonPlush) and unit.summoner_id == owner.unit_id and
                            unit.stat('attack') == 0 and '龙族' in unit.name for unit in spawned))
        return spawned, selected

    def standard_real_two_dice_summons_cover_the_threat_and_save_a_frail_ally(self):
        owner = create_hero('excel_r205', 1)
        ally, enemy, reserve = (create_hero('bard', side) for side in (1, 2, 2))
        board = self.board([(owner, 5, 5), (ally, 6, 5), (enemy, 9, 5), (reserve, 14, 6)],
                           (owner, enemy, ally, reserve))
        owner.current_mana = enemy.current_mana = reserve.current_mana = 0
        owner.cannot_move = enemy.cannot_move = True
        owner.cannot_attack = True
        ally.current_hp = 0.25
        enemy.current_hp = enemy.max_health = 6
        enemy.base_stats.defense, enemy.base_stats.attack, enemy.base_stats.attack_range = 8, 8, 4
        hand = self.skill(owner, 'dragon_plush')
        self.assertEqual(owner.get_skill('dragon_plush')._free_kind(board, owner), 'stationary')
        self.save_board(board, owner, '真实2点各放一只。东邻两格可罩住距4强敌，西邻同样合法但不能保护脆弱友军。')

        wrong = self.restore()
        self.cast_plush(wrong, hand, face=2, manual=['4,4', '4,6'])
        source, victim = wrong.get_unit(enemy.unit_id), wrong.get_unit(ally.unit_id)
        self.advance(wrong, source)
        self.assertTrue(wrong.attack_target_allowed(source, victim)[0])
        self.play(wrong, self.strike(source, victim))
        self.assertNotIn(ally.unit_id, wrong.units)

        def finish(world, choice, manual):
            source, foe, friend = (world.get_unit(unit.unit_id) for unit in (owner, enemy, ally))
            self.assertEqual((choice.get('type'), choice.get('unit_id'), choice.get('skill_code')),
                             ('skill', source.unit_id, 'dragon_plush'))
            new, cells = self.cast_plush(world, choice, face=2, manual=manual)
            self.assertEqual((source.current_mana, source.get_skill('dragon_plush')._free_kind(world, source)),
                             (0, 'periodic'))
            live = [effect for effect in world.field_effects if isinstance(effect, DragonPlushAura)
                    and effect.plush_id in {unit.unit_id for unit in new}]
            self.assertEqual(len(live), 2)
            self.assertTrue(all(effect.covers(world, foe) for effect in live))
            self.advance(world, foe)
            self.assertFalse(world.attack_target_allowed(foe, friend)[0])
            with self.assertRaises(core.ActionError):
                world.perform_action(self.strike(foe, friend))
            self.assertEqual(friend.current_hp, 0.25)
            return dict(spawned=2, survived=0.25, two_actual_covering_auras=True, periodic_free_retained=True), cells

        expected, hand_cells = finish(board, hand, ['6,4', '6,6'])
        trial = self.restore()
        choice = self.choose(trial)
        self.evidence(manual=hand, manual_cells=hand_cells, manual_result=expected, wrong_placement_ally_died=True,
                      standard=choice)
        actual, cells = finish(trial, choice, None)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_cells=hand_cells, manual_result=expected, wrong_placement_ally_died=True,
                      standard=choice, standard_cells=cells, standard_result=actual)

    def enemy_standard_may_attack_either_covering_plush_until_both_are_destroyed(self):
        owner = create_hero('excel_r205', 1)
        ally, enemy = (create_hero('bard', side) for side in (1, 2))
        board = self.board([(owner, 5, 5), (enemy, 7, 5), (ally, 8, 5)],
                           (owner, enemy, ally), initial_units=28)
        owner.current_mana = enemy.current_mana = ally.current_mana = 0
        owner.current_hp = owner.max_health = 5
        owner.base_stats.defense = 20
        ally.current_hp = 0.25
        enemy.cannot_move = True
        enemy.base_stats.attack, enemy.base_stats.attack_range, enemy.base_attack_actions_per_turn = 8, 4, 3
        creatures, cells = self.cast_plush(board, self.skill(owner, 'dragon_plush'), face=2,
                                          manual=['6,4', '6,6'])
        for plush in creatures:
            plush.current_hp = 0.25
        self.advance(board, enemy)
        for plush in creatures:
            self.assertTrue(board.attack_target_allowed(enemy, plush)[0])
            self.assertEqual(board.build_queued_action(self.strike(enemy, plush)).target_unit_ids, [plush.unit_id])
        self.assertFalse(board.attack_target_allowed(enemy, ally)[0])
        self.save_board(board, owner, 'R205-1=A：真实两只绒偶重叠覆盖，敌必须先各击破一只才可转攻低血友军。',
                        initial_summon_cells=cells)
        primary = {unit.unit_id for unit in creatures}

        def finish(world, manual):
            actor, friend = world.get_unit(enemy.unit_id), world.get_unit(ally.unit_id)
            remaining = set(primary)
            steps = []
            when_first = None
            for index in range(3):
                if manual:
                    target_id = creatures[index].unit_id if index < 2 else friend.unit_id
                    action = self.strike(actor, world.get_unit(target_id))
                else:
                    action = self.choose(world)
                self.assertEqual((action.get('type'), action.get('unit_id')), ('attack', actor.unit_id))
                target_id = action.get('target_unit_id')
                if remaining:
                    self.assertIn(target_id, remaining)
                    self.assertFalse(world.attack_target_allowed(actor, friend)[0])
                    remaining.remove(target_id)
                else:
                    self.assertTrue(world.attack_target_allowed(actor, friend)[0])
                    self.assertIn(target_id, {friend.unit_id, owner.unit_id})
                wall, cpu = perf_counter(), process_time()
                self.play(world, action)
                if index == 0:
                    when_first = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
                if index < 2 or target_id == friend.unit_id:
                    self.assertNotIn(target_id, world.units)
                steps.append(action)
            return steps, when_first

        expected, _ = finish(board, True)
        trial = self.restore()
        self.evidence(manual=expected, recognized_overlaps=sorted(primary))
        actual, duration = finish(trial, False)
        self.assertEqual({step['target_unit_id'] for step in actual[:2]}, primary)
        self.evidence(manual=expected, standard=actual, recognized_overlaps=sorted(primary),
                      ordinary_target_restored_after_both_destroyed=True)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=2, choice=actual[0], samples_wall_cpu_ms=[duration],
                    verified_components=['DragonPlushAura'], selection='两个真实覆盖绒偶都合法，防护方普通目标被排除'))

    def standard_can_remove_the_fragile_plush_outside_its_own_aura(self):
        owner, enemy = create_hero('excel_r205', 1), create_hero('bard', 2)
        board = self.board([(owner, 6, 6), (enemy, 9, 6)], (owner, enemy), initial_units=28)
        owner.current_mana = enemy.current_mana = 0
        enemy.cannot_move = True
        enemy.base_stats.attack, enemy.base_stats.attack_range = 8, 6
        creatures, _ = self.cast_plush(board, self.skill(owner, 'dragon_plush'), face=2,
                                      manual=['7,7', '5,6'])
        near, far = sorted(creatures, key=lambda creature: -creature.position.x)
        far.current_hp = .25
        self.advance(board, enemy)
        auras = {field.plush_id: field for field in board.field_effects if isinstance(field, DragonPlushAura)}
        self.assertTrue(auras[near.unit_id].covers(board, enemy))
        self.assertFalse(auras[far.unit_id].covers(board, enemy))
        self.assertFalse(board.attack_target_allowed(enemy, owner)[0])
        self.save_board(board, enemy, '东绒偶覆盖敌人但偏离直线，西绒偶沿直线在范内且残血可击破。')
        with self.assertRaises(core.ActionError):
            board.perform_action(self.strike(enemy, near))
        self.play(board, self.strike(enemy, far))
        self.assertNotIn(far.unit_id, board.units)
        attempt = self.restore()
        choice = self.choose(attempt)
        self.assertEqual((choice['type'], choice['target_unit_id']), ('attack', far.unit_id))
        self.play(attempt, choice)
        self.assertNotIn(far.unit_id, attempt.units)
        self.assertIn(near.unit_id, attempt.units)
        self.evidence(covering=near.unit_id, covering_outside_attack_line=True, noncovering=far.unit_id, standard=choice,
                      noncovering_destroyed=True, ordinary_target_still_locked=True)

    def standard_dragon_mark_funds_the_ancient_allys_next_real_skill(self):
        owner = create_hero('excel_r205', 1)
        hammer, spear, giant = (create_hero('excel_r' + code, 1) for code in ('203', '204', '154'))
        foe = create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (hammer, 4, 4), (spear, 6, 5), (giant, 5, 7), (foe, 13, 5)],
                           (owner, spear, hammer, giant, foe), initial_units=29)
        for unit in (owner, hammer, spear, giant, foe):
            unit.current_mana = 0
        summoned, _ = self.cast_plush(board, self.skill(owner, 'dragon_plush'), face=1, manual=['6,4'])
        plush = summoned[0]
        mark = self.skill(owner, 'dragon_mark')
        haste = self.skill(spear, 'shensu')
        recipients = (owner, hammer, spear, giant, plush)
        before = {unit.unit_id: (unit.max_mana(), unit.stat('speed')) for unit in recipients}
        self.assertCountEqual(board.build_queued_action(mark).target_unit_ids, list(before))
        self.save_board(board, owner, '己方四个古龙本体及直属绒偶提高魔上限。0魔矛星仅靠下一本人轮自然回魔实际使出神速。')

        hold = self.restore()
        unfunded = hold.get_unit(spear.unit_id)
        self.advance(hold, unfunded)
        self.assertEqual(unfunded.current_mana, 0)
        with self.assertRaises(core.ActionError):
            hold.perform_action(haste)

        def finish(world, action):
            source, recipient = world.get_unit(owner.unit_id), world.get_unit(spear.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, 'dragon_mark'))
            self.play(world, action)
            for key, (maximum, speed) in before.items():
                unit = world.get_unit(key)
                self.assertTrue(unit.has_status('龙纹'))
                self.assertEqual((unit.max_mana(), unit.current_mana, unit.stat('speed')), (maximum + 2, 0, speed + 2))
            self.assertFalse(world.get_unit(foe.unit_id).has_status('龙纹'))
            self.assertFalse(source.get_skill('dragon_mark').can_use(world, source, mark)[0])
            self.advance(world, recipient)
            self.assertEqual(recipient.current_mana, 1)
            self.play(world, haste)
            self.assertEqual((recipient.current_mana, recipient.has_status('神速')), (0, True))
            return dict(beneficiaries=sorted(before), conjured_plush_buffed=True, opening_ally_mana=1, actual_haste_paid=1)

        expected = finish(board, mark)
        trial = self.restore()
        standard = self.choose(trial)
        self.evidence(manual=mark, manual_result=expected, unmarked_haste_denied=True, standard=standard)
        actual = finish(trial, standard)
        self.assertEqual(actual, expected)
        self.evidence(manual=mark, manual_result=expected, unmarked_haste_denied=True, standard=standard,
                      standard_result=actual)

    def standard_holds_dragon_mark_that_would_fund_enemy_dragon_skills(self):
        owner = create_hero('excel_r205', 1)
        dragons = [create_hero('excel_r' + code, 2) for code in ('203', '204')]
        fragile = create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (dragons[0], 7, 4), (dragons[1], 7, 6), (fragile, 6, 5)],
                           (owner, fragile, *dragons))
        owner.current_mana = 0
        owner.cannot_move = True
        for foe in dragons:
            foe.current_hp = foe.max_health = 5
            foe.current_mana = 0
        fragile.current_hp, fragile.current_mana, fragile.base_stats.defense = 0.25, 0, 4
        board.blocked_cells.update((x, y) for x in range(4, 7) for y in range(4, 7)
                                   if (x, y) not in {(5, 5), (6, 5)})
        code = 'dragon_mark'
        mark, hand = self.skill(owner, code), self.strike(owner, fragile)
        self.assertFalse(owner.get_skill('dragon_plush').can_use(board, owner)[0])
        self.assertCountEqual(board.build_queued_action(mark).target_unit_ids,
                              [owner.unit_id, *(unit.unit_id for unit in dragons)])
        self.save_board(board, owner, '龙纹除自己只会给敌古龙增加魔上限、提速，以及在后续本人轮回魔；当前普攻可击破残血非古龙。')

        wrong = self.restore()
        self.play(wrong, mark)
        for unit in dragons:
            foe = wrong.get_unit(unit.unit_id)
            self.assertTrue(foe.has_status('龙纹'))
            self.assertEqual((foe.current_mana, foe.max_mana(), foe.stat('speed')),
                             (0, unit.max_mana() + 2, unit.stat('speed') + 2))
        for unit in dragons:
            foe = wrong.get_unit(unit.unit_id)
            self.advance(wrong, foe)
            self.assertEqual(foe.current_mana, 1)
            if unit is dragons[1]:
                self.play(wrong, self.skill(foe, 'shensu'))
                self.assertEqual((foe.current_mana, foe.has_status('神速')), (0, True))
        self.assertTrue(wrong.get_unit(fragile.unit_id).alive)

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id')), ('attack', source.unit_id))
            self.play(world, action)
            self.assertNotIn(fragile.unit_id, world.units)
            self.assertEqual(source.get_skill(code).uses_this_battle, 0)
            self.assertTrue(all(not world.get_unit(foe.unit_id).has_status('龙纹') for foe in dragons))
            return dict(defeated=fragile.unit_id, no_enemy_buffs=True, preserved_ultimate=True)

        expected = finish(board, hand)
        trial = self.restore()
        standard = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, mistaken_mark=mark, enemies_gained_two_cap_and_next_owner_turn_regen=True,
                      standard=standard)
        actual = finish(trial, standard)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, mistaken_mark=mark, enemies_gained_two_cap_and_next_owner_turn_regen=True,
                      standard=standard, standard_result=actual)
