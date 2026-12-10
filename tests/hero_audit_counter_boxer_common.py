"""R206 exact thirty-unit native common skill preferences and rule boundaries."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_counter_boxer_choices import CounterBoxerChoices, Position, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class CounterBoxerCommon(CounterBoxerChoices):
    def compare_active(self, board, hand, settle, **context):
        expected = settle(board, hand)
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, standard=picked, **context)
        actual = settle(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=picked, standard_result=actual, **context)

    def standard_protection_saves_ranged_hits_when_counter_is_unavailable(self):
        boxer = create_hero('excel_r206', 1)
        first, second = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(boxer, 5, 5), (first, 9, 5), (second, 5, 9)], (first, second, boxer))
        boxer.current_hp, boxer.current_mana = 0.25, 2
        first.base_attack_actions_per_turn = 2
        for foe in (first, second):
            foe.current_mana, foe.base_stats.attack, foe.base_stats.attack_range = 0, 8, 4
        incoming = self.strike(first, boxer)
        board.perform_action(incoming)
        self.assertEqual((board.pending_chain.queued_action.speed, board.pending_chain.current_unit_id()),
                         (1, boxer.unit_id))
        native = {option.action_code: option for option in board.pending_chain.options_by_unit[boxer.unit_id]}
        self.assertTrue({'block', 'protection'} <= native.keys())
        self.assertFalse({'counter', 'boxer_block_counter'} & native.keys())
        self.assertEqual(native['protection'].chain_speed, 2)
        self.save_board(board, boxer, '第一名敌军4格致命远射，不能反击且单格挡仍死。保护同轮仅付一次，另一敌轮重新可用。')

        for use_plain_block in (False, True):
            fatal = self.restore()
            if use_plain_block:
                self.play(fatal, self.reaction(boxer, 'block'))
            else:
                self.settle(fatal)
            self.assertNotIn(boxer.unit_id, fatal.units)

        hand = self.reaction(boxer, 'protection') | dict(target_unit_ids=[boxer.unit_id])
        wrong_target = next(unit for unit in board.player_units(boxer.player_id) if unit is not boxer)
        invalid = hand | {'target_unit_ids': [wrong_target.unit_id]}
        with self.assertRaises(core.ActionError):
            board.perform_action(invalid)
        self.assertEqual(boxer.current_mana, 2)

        def finish(world, command):
            source, foe, next_foe = (world.get_unit(unit.unit_id) for unit in (boxer, first, second))
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('action_code')),
                             ('chain_react', source.unit_id, 'protection'))
            wall, cpu = perf_counter(), process_time()
            self.play(world, command)
            duration = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                              source.get_skill('protection').uses_this_turn), (0.25, 1, 1, 1))
            world.perform_action(self.strike(foe, source))
            choices = world.reaction_snapshot_for(source)['actions']
            self.assertNotIn('protection', {option['action_code'] for option in choices})
            self.settle(world)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 1, 0))
            self.advance(world, next_foe)
            world.perform_action(self.strike(next_foe, source))
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, hand)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 1))
            self.advance(world, source)
            self.assertEqual(source.total_shields(), 0)
            return dict(survived_three_hits=True, first_paid_mana=1, valid_again_in_other_slot=True,
                        unused_final_shield_expired=True), duration

        expected, _ = finish(board, hand)
        trial = self.restore()
        target = trial.get_unit(boxer.unit_id)
        options = trial.reaction_snapshot_for(target)['actions']
        picked = ai.choose_chain_reaction(trial, target, options, 'standard')
        self.evidence(incoming=incoming, manual=hand, manual_result=expected,
                      block_alone_fatal=True, counters_out_of_range=True, standard=picked)
        self.assertIsNotNone(picked)
        actual, duration = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(incoming=incoming, manual=hand, manual_result=expected,
                      block_alone_fatal=True, counters_out_of_range=True, standard=picked, standard_result=actual)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=picked, samples_wall_cpu_ms=[duration],
                    verified_components=['protection'], selection='格挡救不了的真致命远射，由付费保护挡伤'))

    def standard_fly_leap_crosses_a_real_ally_and_opens_two_healing_punches(self):
        owner = create_hero('excel_r206', 1)
        ally, occupied, near, second = (create_hero('bard', side) for side in (1, 1, 2, 2))
        board = self.board([(owner, 4, 5), (ally, 5, 5), (occupied, 4, 8), (near, 8, 5), (second, 7, 6)],
                           (owner, near, second, ally, occupied))
        owner.current_mana, owner.current_hp, owner.max_health = 1, 1, 2
        ally.current_mana = occupied.current_mana = 0
        near.current_hp = 0.25
        second.current_hp = second.max_health = 3
        for foe in (near, second):
            foe.current_mana, foe.base_stats.defense = 0, 4
        board.blocked_cells.update((x, y) for x in range(2, 10) for y in (4, 6) if (x, y) not in {(4, 6), (7, 6)})
        control = self.skill(owner, 'fly_leap', x=7, y=5)
        rejects = [dict(type='move', unit_id=owner.unit_id, x=7, y=5),
                   self.skill(owner, 'fly_leap', x=6, y=5), self.skill(owner, 'fly_leap', x=8, y=5),
                   self.skill(owner, 'fly_leap', x=7, y=3), self.skill(owner, 'fly_leap', x=4, y=8),
                   self.strike(owner, near)]
        for invalid in rejects:
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.position, owner.current_mana), (Position(4, 5), 1))
        self.save_board(board, owner, '普通位移被友军堵死，1魔恰三格飞跃进入两个真实拳距，之后两拳各吸血1/4。')

        def finish(world, choice):
            source, blocker, victim, durable = (world.get_unit(unit.unit_id) for unit in (owner, ally, near, second))
            self.assertEqual((choice.get('type'), choice.get('unit_id'), choice.get('skill_code')),
                             ('skill', source.unit_id, 'fly_leap'))
            self.play(world, choice)
            self.assertEqual((source.position, blocker.position, source.current_mana, source.normal_move_actions_used,
                              source.get_skill('fly_leap').uses_this_turn),
                             (Position(7, 5), Position(5, 5), 0, 0, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(source, 'fly_leap', x=4, y=5))
            self.play(world, self.strike(source, victim))
            self.assertNotIn(near.unit_id, world.units)
            self.assertEqual((source.current_hp, source.attacks_used), (1.25, 1))
            self.play(world, self.strike(source, durable))
            self.assertEqual((source.current_hp, source.attacks_used, durable.current_hp), (1.5, 2, 2.75))
            with self.assertRaises(core.ActionError):
                world.perform_action(self.strike(source, durable))
            landing = source.position.to_dict()
            self.advance(world, source)
            self.play(world, self.skill(source, 'fly_leap', x=4, y=5))
            self.assertEqual((source.position, source.current_mana, source.get_skill('fly_leap').uses_this_turn),
                             (Position(4, 5), 0, 1))
            return dict(actual_landing=landing, fee=1, punches=2, healed=0.5, second_leap_denied=True,
                        next_turn_leap_paid=True)

        self.compare_active(board, control, finish)

    def standard_paid_pierce_reaches_out_of_melee_and_respects_shields_and_two_use_limit(self):
        owner = create_hero('excel_r206', 1)
        first, second, ward = [create_hero('bard', 2) for _ in range(3)]
        ally = create_hero('bard', 1)
        board = self.board([(owner, 5, 5), (first, 6, 5), (second, 7, 5), (ward, 5, 7), (ally, 5, 4)],
                           (owner, ward, first, second, ally))
        owner.current_mana, owner.current_hp, owner.max_health, owner.cannot_move = 3, 1, 2, True
        for unit in (first, second, ward, ally):
            unit.current_mana, unit.base_stats.defense = 0, 4
        for unit in (first, second):
            unit.current_hp, unit.physical_immunity = 0.25, True
        ward.current_hp, ward.max_health, ward.shields = 6, 6, 1
        ally.current_hp = 0.25
        code = 'pierce'
        hand = self.skill(owner, code, cells=[dict(x=x, y=5) for x in (6, 7)])
        shielded = self.skill(owner, code, cells=[dict(x=5, y=y) for y in (6, 7)])
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id, second.unit_id])
        for bad in (self.strike(owner, second), self.skill(owner, code, target_unit_id=second.unit_id),
                    self.skill(owner, code, cells=[dict(x=x, y=5) for x in (7, 8)])):
            with self.assertRaises(core.ActionError):
                board.perform_action(bad)
        self.save_board(board, owner, '近格敌军物免，第二格敌军在拳距外，两格穿刺能正式同时击破并且不吸血。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, first))
        self.assertEqual((ordinary.get_unit(first.unit_id).current_hp, ordinary.get_unit(owner.unit_id).current_hp),
                         (0.25, 1))

        def finish(world, choice):
            source, witness = world.get_unit(owner.unit_id), world.get_unit(ward.unit_id)
            native = source.get_skill(code)
            self.assertEqual((choice.get('type'), choice.get('unit_id'), choice.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.assertCountEqual(world.build_queued_action(choice).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, choice)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            self.assertEqual((source.current_mana, source.current_hp, source.attacks_used, native.uses_this_turn),
                             (1.5, 1, 0, 1))
            self.play(world, shielded)
            self.assertEqual((source.current_mana, native.uses_this_turn, witness.current_hp, witness.total_shields()),
                             (0, 2, 6, 0))
            source.gain_mana(1.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(shielded)
            self.advance(world, source)
            self.play(world, shielded)
            self.assertEqual((source.current_mana, source.current_hp, witness.current_hp, native.uses_this_turn),
                             (0, 1, 5.75, 1))
            return dict(two_kills=True, first_fee=1.5, shield_absorbed=True, no_lifesteal=True,
                        refused_third_and_renewed=True)

        self.compare_active(board, hand, finish)

    def standard_holds_paid_pierce_when_free_punch_kills_and_heals(self):
        owner = create_hero('excel_r206', 1)
        victim, reserve = [create_hero('bard', 2) for _ in range(2)]
        allies = [create_hero('bard', 1) for _ in range(2)]
        board = self.board([(owner, 5, 5), (victim, 6, 5), (reserve, 11, 5), (allies[0], 4, 5), (allies[1], 5, 4)],
                           (owner, victim, reserve, *allies))
        owner.current_mana, owner.current_hp, owner.max_health, owner.cannot_move = 1.5, 1, 2, True
        for unit in (victim, *allies):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.25, 0, 4
        reserve.current_mana = 0
        hand = self.strike(owner, victim)
        paid = self.skill(owner, 'pierce', cells=[dict(x=x, y=5) for x in (6, 7)])
        self.save_board(board, owner, '同一贴身残血敌，两种方式都能击破；普通拳还可吸血并保存1.5魔。')

        wrong = self.restore()
        self.play(wrong, paid)
        source = wrong.get_unit(owner.unit_id)
        self.assertNotIn(victim.unit_id, wrong.units)
        self.assertEqual((source.current_mana, source.current_hp, source.attacks_used), (0, 1, 0))

        def finish(world, choice):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((choice.get('type'), choice.get('target_unit_id')), ('attack', victim.unit_id))
            self.play(world, choice)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((source.current_mana, source.current_hp, source.attacks_used,
                              source.get_skill('pierce').uses_this_turn), (1.5, 1.25, 1, 0))
            return dict(target_destroyed=True, mana_preserved=1.5, healed=0.25)

        self.compare_active(board, hand, finish, dominated_paid_alternative=paid)
