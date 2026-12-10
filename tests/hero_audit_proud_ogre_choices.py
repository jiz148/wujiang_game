"""Signed thirty-unit choices for R199's five native abilities."""

from pathlib import Path
import random
from time import perf_counter, process_time

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json

Position = core.Position


class ProudOgreChoices(MirrorCommonAudit):
    def board(self, pieces, order, *, filler_side=2):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.chess_rng = random.Random(seed)
        battle.fast_ai_simulation = False
        battle.record_live_visual_events = False
        for unit, x, y in pieces:
            battle.add_unit(unit, Position(x, y))
        for index in range(30 - len(pieces)):
            battle.add_unit(create_hero('bard', filler_side), Position(1 + index % 13, 12 + index // 13))
        battle.configure_turn_order([unit.unit_id for unit in order])
        battle.start_battle()
        return battle

    @staticmethod
    def attack(actor, target):
        return dict(type='attack', unit_id=actor.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def move(actor, destination):
        return dict(type='move', unit_id=actor.unit_id, **destination.to_dict())

    @staticmethod
    def chosen(board):
        action, _ = ai.choose_turn_bundle_action(board, board.current_turn_bundle_units(), 'standard')
        return action

    @staticmethod
    def evidence(**data):
        atomic_json(Path('outcome.json'), data)

    def assert_cast(self, action, actor, code):
        self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                         ('skill', actor.unit_id, code))

    def hormone_opens_a_real_attack_and_ai_preserves_the_second_dose(self):
        owner, first, second = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 1, 4), (first, 9, 6), (second, 10, 6)], (owner, first, second))
        self.play(board, self.skill(owner, 'fly_leap', x=4, y=4))
        self.assertEqual((owner.position, owner.normal_move_actions_used), (Position(4, 4), 0))
        owner.current_mana = 4
        for enemy in (first, second):
            enemy.base_stats.defense, enemy.current_mana, enemy.current_hp = 1, 0, 0.125
        self.assertEqual((owner.stat('speed'), owner.targeting_range(),
                          board.distance_between_units(owner, first), board.distance_between_units(owner, second)),
                         (3, 1, 5, 6))
        hand = self.skill(owner, 'ogre_hormone')
        self.save_board(board, owner, '飞跃已经实际用掉。近敌距5，需要由速3升4才可普通移动后普攻；另一敌距6，可区分同回合连续花第二份1.5魔')

        def possible_landings(world, source, target, steps):
            destinations = world.reachable_positions(source, max_distance=steps, use_movement_cost=True)
            return sorted((cell for cell in destinations if cell.distance_to(target.position) == 1),
                          key=lambda cell: (cell.y, cell.x))

        self.assertFalse(possible_landings(board, owner, first, 3))

        def finish(world, action, *, standard):
            source, target = world.get_unit(owner.unit_id), world.get_unit(first.unit_id)
            self.assert_cast(action, source, 'ogre_hormone')
            self.play(world, action)
            self.assertEqual((source.stat('speed'), source.current_mana, source.get_skill('ogre_hormone').uses_this_turn),
                             (4, 2.5, 1))
            self.assertFalse(possible_landings(world, source, world.get_unit(second.unit_id), 4))
            self.assertTrue(possible_landings(world, source, world.get_unit(second.unit_id), 5))
            landings = possible_landings(world, source, target, 4)
            self.assertTrue(landings)
            move = self.chosen(world) if standard else self.move(source, landings[0])
            self.assertEqual((move.get('type'), move.get('unit_id')), ('move', source.unit_id))
            self.play(world, move)
            self.assertIn(source.position, landings)
            self.assertTrue(world.unit_target_in_range_and_line(source, target, source.targeting_range()))
            self.play(world, self.attack(source, target))
            self.assertNotIn(target.unit_id, world.units)
            self.assertEqual((source.stat('speed'), source.get_skill('ogre_hormone').uses_this_turn), (4, 1))
            return dict(dose=action, movement=move, target=target.unit_id, speed=4, mana_after_dose=2.5)

        expected = finish(board, hand, standard=False)
        unrestricted = self.restore()
        source = unrestricted.get_unit(owner.unit_id)
        for _ in range(2):
            self.play(unrestricted, hand)
        self.assertEqual((source.stat('speed'), source.current_mana, source.get_skill('ogre_hormone').uses_this_turn),
                         (5, 1, 2))

        blocked = self.restore()
        blocked.blocked_cells.update((7, y) for y in range(blocked.height))
        source, victim = blocked.get_unit(owner.unit_id), blocked.get_unit(first.unit_id)
        self.assertEqual(blocked.distance_between_units(source, victim), 5)
        self.assertFalse(possible_landings(blocked, source, victim, 4))
        declined = self.chosen(blocked)

        trial = self.restore()
        picked = self.chosen(trial)
        self.evidence(manual=expected, standard_first=picked, wall_standard=declined,
                      player_two_doses=dict(speed=5, mana=1, same_turn_uses=2))
        actual = finish(trial, picked, standard=True)
        self.assertEqual(actual['target'], expected['target'])
        self.evidence(manual=expected, standard=actual, wall_standard=declined,
                      player_two_doses=dict(speed=5, mana=1, same_turn_uses=2))
        self.assertNotEqual(declined.get('skill_code'), 'ogre_hormone')

    def eye_locks_the_enemy_whose_next_skill_is_real(self):
        owner, victim, warded = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (victim, 6, 5), (warded, 5, 6)], (owner, victim, warded))
        owner.cannot_attack = owner.cannot_move = True
        owner.current_mana = 0
        victim.base_stats.defense, victim.shields = 9, 1
        warded.magic_immunity = warded.physical_immunity = True
        self.assertEqual(victim.get_skill('great_holy_light').uses_this_battle, 0)
        self.save_board(board, owner, '两个相邻敌人，一人有盾且下一轮真能开大圣光，另一人魔免')
        hand = self.skill(owner, 'ogre_eye', target_unit_id=victim.unit_id)
        ineffective = self.skill(owner, 'ogre_eye', target_unit_id=warded.unit_id)
        buff = self.skill(victim, 'great_holy_light')

        def finish(world, action):
            source, target = world.get_unit(owner.unit_id), world.get_unit(victim.unit_id)
            self.assert_cast(action, source, 'ogre_eye')
            self.assertEqual(action['target_unit_id'], target.unit_id)
            hp = target.current_hp
            self.play(world, action)
            lock = target.get_status('食人魔魔眼封技')
            self.assertIsNotNone(lock)
            self.assertEqual((target.current_hp, target.total_shields(), lock.duration), (hp, 0, 3))
            self.assertEqual(source.get_skill('ogre_eye').uses_this_battle, 1)
            self.advance(world, target)
            with self.assertRaises(core.ActionError):
                world.perform_action(buff)
            self.play(world, self.move(target, Position(6, 4)))
            self.play(world, self.attack(target, source))
            self.assertEqual((target.normal_move_actions_used, target.attacks_used), (1, 1))
            return dict(target=target.unit_id, disabled_skill=buff, duration=3,
                        shield_consumed=True, ordinary_move_and_attack=True)

        expected = finish(board, hand)
        control = self.restore()
        self.play(control, ineffective)
        self.assertFalse(control.get_unit(warded.unit_id).has_status('食人魔魔眼封技'))
        target = control.get_unit(victim.unit_id)
        self.advance(control, target)
        self.play(control, buff)
        self.assertEqual(target.get_skill('great_holy_light').uses_this_battle, 1)
        trial = self.restore()
        picked = self.chosen(trial)
        self.evidence(manual=expected, immune_direction=ineffective, control_used_buff=True, standard=picked)
        actual = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=expected, immune_direction=ineffective, control_used_buff=True,
                      standard=picked, standard_result=actual)

    def tripwire_stops_the_mobile_enemy_instead_of_an_immobile_target(self):
        owner, victim, stopper = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (victim, 6, 5), (stopper, 5, 6)], (owner, victim, stopper))
        stopper.cannot_move = True
        self.play(board, self.skill(owner, 'ogre_eye', target_unit_id=stopper.unit_id))
        self.advance(board, owner)
        owner.current_mana, owner.cannot_move, owner.cannot_attack = 0, True, True
        victim.base_stats.speed, victim.base_stats.defense = 5, 9
        stopper.base_stats.defense = 9
        victim.shields = victim.dodge_charges = 1
        self.assertFalse(owner.get_skill('ogre_eye').can_use(board, owner)[0])
        hand = self.skill(owner, 'ogre_tripwire', target_unit_id=victim.unit_id)
        wasted = self.skill(owner, 'ogre_tripwire', target_unit_id=stopper.unit_id)
        flee = self.move(victim, Position(8, 5))
        self.save_board(board, owner, '魔眼实际用过。两个相邻合法受体，只有高速敌人有真实撤离路径；它有盾和一枚回避')

        def finish(world, action):
            source, target = world.get_unit(owner.unit_id), world.get_unit(victim.unit_id)
            self.assert_cast(action, source, 'ogre_tripwire')
            self.assertEqual(action['target_unit_id'], target.unit_id)
            before = target.current_hp
            self.play(world, action)
            self.assertTrue(target.has_status('绊马索禁移'))
            self.assertEqual((target.current_hp, target.total_shields(), target.dodge_charges,
                              source.get_skill('ogre_tripwire').cooldown_remaining), (before, 0, 1, 3))
            self.advance(world, target)
            with self.assertRaises(core.ActionError):
                world.perform_action(flee)
            self.assertEqual(target.position, Position(6, 5))
            self.advance(world, target)
            self.assertFalse(target.has_status('绊马索禁移'))
            self.play(world, flee)
            self.assertEqual(target.position, Position(8, 5))
            return dict(target=target.unit_id, blocked_one_turn=True, shield_consumed=True, dodge_remaining=1)

        expected = finish(board, hand)
        control = self.restore()
        self.play(control, wasted)
        target = control.get_unit(victim.unit_id)
        self.advance(control, target)
        self.play(control, flee)
        self.assertEqual(target.position, Position(8, 5))
        trial = self.restore()
        picked = self.chosen(trial)
        preparation = None
        if picked.get('skill_code') == 'drain_mana':
            preparation = picked
            self.assertEqual(picked['target_unit_id'], victim.unit_id)
            self.play(trial, picked)
            self.assertEqual(trial.get_unit(victim.unit_id).total_shields(), 0)
            picked = self.chosen(trial)
        self.evidence(manual=expected, inferior=wasted, control_moved=flee,
                      standard_preparation=preparation, standard=picked)
        actual = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=expected, inferior=wasted, control_moved=flee,
                      standard_preparation=preparation, standard=picked, standard_result=actual)

    def onslaught_finishes_the_shielded_enemy_without_striking_an_ally(self):
        owner, victim, ally = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 2), ('bard', 1)))
        board = self.board([(owner, 5, 5), (victim, 6, 5), (ally, 5, 6)], (owner, victim, ally))
        owner.current_hp, owner.current_mana = 0.25, 0
        victim.current_hp, victim.max_health, victim.base_stats.defense = 2, 2, 1
        victim.current_mana, victim.shields, victim.magic_immunity = 0, 1, True
        ally.current_hp = ally.max_health = 5
        ally.base_stats.defense = 1
        defense = owner.stat('defense')
        self.save_board(board, owner, '东敌有盾和两血，单普通攻击只破盾。南方邻格是可误伤友军。敌人魔免以隔离无效控制。')

        def swing(dx, dy):
            return self.skill(owner, 'ogre_onslaught', direction=dict(dx=dx, dy=dy))

        def finish(world, command):
            source, friendly = world.get_unit(owner.unit_id), world.get_unit(ally.unit_id)
            self.assert_cast(command, source, 'ogre_onslaught')
            self.assertEqual(command['direction'], {'dx': 1, 'dy': 0})
            self.play(world, command)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((source.attacks_used, source.get_skill('ogre_onslaught').cooldown_remaining), (0, 2))
            self.assertEqual((source.current_hp, source.current_mana, source.stat('defense')),
                             (source.max_health, source.max_mana(), defense + 1))
            self.assertEqual(friendly.current_hp, 5)
            return dict(defeated=victim.unit_id, ally_hp=5, native_attacks_spent=0, growth=1, restored=True)

        expected = finish(board, swing(1, 0))
        ordinary = self.restore()
        self.play(ordinary, self.attack(ordinary.get_unit(owner.unit_id), ordinary.get_unit(victim.unit_id)))
        self.assertEqual((ordinary.get_unit(victim.unit_id).current_hp, ordinary.get_unit(victim.unit_id).total_shields()),
                         (2, 0))
        misplaced = self.restore()
        self.play(misplaced, swing(0, 1))
        mistaken_hp = misplaced.get_unit(ally.unit_id).current_hp
        self.assertLess(mistaken_hp, 5)
        trial = self.restore()
        picked = self.chosen(trial)
        self.evidence(manual=expected, single_hit_enemy_hp=2, wrong_direction_ally_hp=mistaken_hp, standard=picked)
        actual = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=expected, single_hit_enemy_hp=2, wrong_direction_ally_hp=mistaken_hp,
                      standard=picked, standard_result=actual)

    def call_trades_mana_cap_and_enables_a_real_allied_followup(self):
        owner, relay, foe, already = (create_hero(code, side) for code, side in (
            ('excel_r199', 1), ('bard', 1), ('bard', 2), ('bard', 1)))
        board = self.board([(owner, 5, 5), (relay, 12, 5), (foe, 7, 5), (already, 7, 6)],
                           (owner, relay, foe, already))
        owner.cannot_move = owner.cannot_attack = True
        owner.current_mana = relay.current_mana = foe.current_mana = 0
        relay.base_stats.speed, relay.base_stats.attack_range = 1, 1
        foe.current_hp, foe.base_stats.defense = 0.125, 1
        self.assertGreater(board.distance_between_units(relay, foe), relay.normal_move_distance() + relay.targeting_range())
        hand = self.skill(owner, 'ogre_call', option_code='mana', target_unit_id=relay.unit_id)
        self.save_board(board, owner, '一名队友原五格外无法接敌，另一队友已在敌旁。召集前格使远处队友下一行动可击破。')

        def finish(world, command, *, automatic=False, rear=False):
            source, helper, target = (world.get_unit(unit.unit_id) for unit in (owner, relay, foe))
            self.assert_cast(command, source, 'ogre_call')
            self.assertEqual((command.get('option_code'), command.get('target_unit_id')), ('mana', helper.unit_id))
            before = source.max_mana()
            world.perform_action(command)
            while world.pending_chain is not None and world.pending_damage_choice is None:
                world.perform_action({'type': 'chain_skip'})
            prompt = world.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual((prompt['kind'], source.max_mana()), ('required_placement', before))
            hand_landing = '4,5' if rear else '6,5'
            self.assertIn(hand_landing, prompt['options'])
            if automatic:
                def timed_choice():
                    wall, cpu = perf_counter(), process_time()
                    action = ai.choose_damage_choice_action(world)
                    return action, [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]

                placement, elapsed = timed_choice()
                samples = [elapsed]
                if elapsed[0] > 200:
                    for _ in range(2):
                        repeated, elapsed = timed_choice()
                        self.assertEqual(repeated, placement)
                        self.assertEqual(world.pending_damage_choice, prompt)
                        samples.append(elapsed)
                atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(world.all_units()),
                            candidates=len(prompt['options']), legal_landings=prompt['options'], choice=placement,
                            seed=self.audit_spec['seed'], verified_components=['ogre_call_placement'],
                            samples_wall_cpu_ms=samples, selection='正式召集后的必选落格及标准评分'))
            else:
                placement = dict(type='damage_choice', unit_id=source.unit_id, target_unit_id=hand_landing)
            self.play(world, placement)
            self.assertEqual((source.position, source.max_mana(), source.current_mana), (Position(5, 5), before - 1, 0))
            self.advance(world, helper)
            can_hit = world.unit_target_in_range_and_line(helper, target, helper.targeting_range())
            if can_hit:
                self.play(world, self.attack(helper, target))
            else:
                self.assertGreater(world.distance_between_units(helper, target),
                                   helper.normal_move_distance() + helper.targeting_range())
            return dict(placement=placement, hitter=helper.unit_id, enemy_defeated=target.unit_id not in world.units,
                        sacrificed_cap=before - source.max_mana())

        expected = finish(board, hand)
        rear = finish(self.restore(), hand, rear=True)
        self.assertEqual((expected['enemy_defeated'], rear['enemy_defeated']), (True, False))
        trial = self.restore()
        picked = self.chosen(trial)
        self.evidence(manual_declaration=hand, manual_result=expected, inferior_landing=rear, standard=picked)
        actual = finish(trial, picked, automatic=True)
        for key in ('hitter', 'enemy_defeated', 'sacrificed_cap'):
            self.assertEqual(actual[key], expected[key])
        self.evidence(manual_declaration=hand, manual_result=expected, inferior_landing=rear,
                      standard=picked, standard_result=actual)
