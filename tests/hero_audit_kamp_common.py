"""R207 exact-thirty choices for Light Wall, paid and granted Pierce, and Fly Leap."""

from pathlib import Path
from types import SimpleNamespace
from time import perf_counter, process_time

from hero_audit_kamp_choices import KampChoices, Position, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class KampCommon(KampChoices):
    @staticmethod
    def light_wall(source, target):
        return dict(type='chain_react', unit_id=source.unit_id,
                    action_code='light_wall', target_unit_ids=[target.unit_id])

    def standard_light_wall_saves_a_range_four_ally_with_actual_kamp_aftershock(self):
        owner = create_hero('excel_r207', 1)
        friend, witness, enemy = [create_hero('bard', side) for side in (1, 1, 2)]
        board = self.board([(owner, 4, 5), (friend, 8, 5), (witness, 4, 8), (enemy, 8, 4)],
                           (enemy, owner, friend, witness))
        owner.current_mana, friend.current_mana, friend.current_hp = 1, 0, 0.25
        enemy.base_stats.attack, enemy.current_mana = 8, 0
        witness.current_hp = witness.max_health = 8
        incoming = self.strike(enemy, friend)
        board.perform_action(incoming)
        self.assertEqual((board.pending_chain.queued_action.speed, board.pending_chain.current_unit_id()),
                         (1, owner.unit_id))
        self.assertEqual(owner.get_skill('light_wall').chain_speed, 2)
        hand = self.light_wall(owner, friend)
        self.save_board(board, owner, '敌方真普攻威胁四格直线残血友军。光墙挡住该伤，落在三格边沿的健康旁友受坎普余波。')

        omitted = self.restore()
        self.settle(omitted)
        self.assertNotIn(friend.unit_id, omitted.units)
        self.assertEqual(omitted.get_unit(witness.unit_id).current_hp, 8)

        def finish(world, command):
            source, target, bystander = (world.get_unit(unit.unit_id) for unit in (owner, friend, witness))
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('action_code'),
                              command.get('target_unit_ids')), ('chain_react', source.unit_id, 'light_wall',
                                                                [target.unit_id]))
            self.play(world, command)
            self.assertEqual((source.current_mana, target.current_hp, target.total_shields(),
                              bystander.current_hp), (0, 0.25, 0, 7.5))
            return dict(fee=1, protected_hp=target.current_hp, shields_after_chain=target.total_shields(),
                        actual_witness_aftershock=0.5)

        expected = finish(board, hand)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        actions = trial.reaction_snapshot_for(source)['actions']
        self.assertEqual(len(trial.all_units()), 30)
        start_wall, start_cpu = perf_counter(), process_time()
        picked = ai.choose_chain_reaction(trial, source, actions, 'standard')
        sample = [(perf_counter() - start_wall) * 1000, (process_time() - start_cpu) * 1000]
        self.evidence(manual=hand, manual_result=expected, standard=picked, skipped_defeats_ally=True)
        self.assertIsNotNone(picked)
        actual = finish(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=picked, standard_result=actual,
                      skipped_defeats_ally=True)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(actions), choice=picked, samples_wall_cpu_ms=[sample],
                    verified_components=['light_wall'], selection='速度2光墙保下四格直线友军，真实余波另外结算'))

    def pierce_opportunity(self, *, sword):
        owner = create_hero('excel_r207', 1)
        first, second, ward, spent_target, striker = [create_hero('bard', 2) for _ in range(5)]
        fragile = create_hero('bard', 1)
        sponsors = [create_hero('excel_r' + code, 1) for code in ('041', '047', '055')] if sword else []
        pieces = [(owner, 5, 5), (first, 6, 5), (second, 7, 5), (ward, 5, 7),
                  (spent_target, 5, 1), (striker, 10, 5), (fragile, 9, 5)]
        pieces.extend((member, 10 + index * 2, 8) for index, member in enumerate(sponsors))
        board = self.board(pieces, (owner, striker, spent_target, ward, first, second, fragile))
        native, grant = 'pierce', 'chess_synergy_pierce'
        self.assertIn(native, owner.skill_map())
        self.assertNotIn(grant, owner.skill_map())
        bond = None
        if sword:
            team = [owner, *sponsors]
            catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                       for unit in team}
            members = [SimpleNamespace(code=unit.hero_code) for unit in team]

            def sword_entry(lineup):
                return next(row for row in synergy_counts(lineup, catalog)
                            if (row['category'], row['name']) == ('role', '剑士'))

            below, bond = sword_entry(members[:-1]), sword_entry(members)
            self.assertEqual((below['tier'], below['count'], bond['tier'], bond['count']), (0, 2, 1, 3))
            field = SynergyField({1: [bond]})
            board.add_field_effect(field)
            field.apply_initial(board)
            self.assertNotIn(grant, first.skill_map())
            self.assertEqual((owner.get_skill(grant).mana_cost, owner.get_skill(grant).max_uses_per_turn), (0, 1))
        owner.current_mana, owner.cannot_move = 2.5, True
        for foe in (first, second, ward, spent_target, striker):
            foe.current_mana = 0
        for foe in (first, second):
            foe.current_hp, foe.max_health, foe.base_stats.defense, foe.physical_immunity = 0.75, 4, 4, True
        ward.current_hp = ward.max_health = 4
        ward.shields = 4
        spent_target.current_hp, spent_target.shields = 5, 1
        striker.base_stats.attack, fragile.current_mana, fragile.current_hp = 8, 0, 0.25
        chain = 'kamp_chain_lightning'
        self.play(board, self.skill(owner, chain, target_unit_ids=[spent_target.unit_id]))
        self.assertEqual((owner.current_mana, owner.get_skill(chain).uses_this_turn,
                          first.current_hp, second.current_hp, ward.total_shields()), (1.5, 1, 0.5, 0.5, 3))
        self.assertFalse(owner.get_skill('kamp_lightning_blast').can_use(board, owner)[0])
        return board, owner, first, second, ward, striker, fragile, bond

    def assert_choice_double_pierce(self, world, owner, targets, action, code, remainder):
        source = world.get_unit(owner.unit_id)
        self.assertIsNotNone(action)
        self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                         ('skill', code, source.unit_id))
        self.assertCountEqual(world.build_queued_action(action).target_unit_ids,
                              [target.unit_id for target in targets])
        self.play(world, action)
        self.assertTrue(all(target.unit_id not in world.units for target in targets))
        self.assertEqual((source.current_mana, source.get_skill(code).uses_this_turn, source.attacks_used),
                         (remainder, 1, 0))
        return source

    def standard_paid_pierce_double_kills_where_normal_hit_only_yields_aftershock(self):
        board, owner, first, second, ward, _, _, _ = self.pierce_opportunity(sword=False)
        code = 'pierce'
        hand = self.skill(owner, code, cells=[foe.position.to_dict() for foe in (first, second)])
        south = self.skill(owner, code, cells=[dict(x=5, y=6), ward.position.to_dict()])
        self.assertEqual((owner.get_skill(code).mana_cost, owner.get_skill(code).max_uses_per_turn), (1.5, 2))
        self.save_board(board, owner, '正式闪电链已用，余波已扣双敌至半血。物免挡普攻，两格付费穿刺杀双敌。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, first))
        self.assertEqual([ordinary.get_unit(foe.unit_id).current_hp for foe in (first, second)], [0.25, 0.25])
        blocked = self.restore()
        self.play(blocked, south)
        target = blocked.get_unit(ward.unit_id)
        self.assertEqual((target.current_hp, target.total_shields()), (4, 1))

        def finish(world, command):
            self.assert_choice_double_pierce(world, owner, (first, second), command, code, 0)
            return dict(kills=2, paid=1.5, attacks_used=0)

        self.compare_active(board, hand, finish, actual_basic_leaves_both_at=0.25,
                            ward_control_hp=4, ward_shields_consumed=2)

    def standard_uses_equivalent_free_sword_pierce_to_fund_a_real_light_wall(self):
        board, owner, first, second, ward, striker, fragile, bond = self.pierce_opportunity(sword=True)
        native, grant = 'pierce', 'chess_synergy_pierce'
        east = [foe.position.to_dict() for foe in (first, second)]
        south = [dict(x=5, y=6), ward.position.to_dict()]
        free, paid = self.skill(owner, grant, cells=east), self.skill(owner, native, cells=east)
        repeat = self.skill(owner, grant, cells=south)
        incoming = self.strike(striker, fragile)
        wall = self.light_wall(owner, fragile)
        self.save_board(board, owner, '三个其他真剑士实装免费穿刺。同一穿刺双杀，只有0费留足魔救下一手远端友军。')

        paid_world = self.restore()
        self.assert_choice_double_pierce(paid_world, owner, (first, second), paid, native, 0)
        self.advance(paid_world, paid_world.get_unit(striker.unit_id))
        self.play(paid_world, incoming)
        self.assertNotIn(fragile.unit_id, paid_world.units)

        clocks = self.restore()
        clock_source = self.assert_choice_double_pierce(clocks, owner, (first, second), free, grant, 1.5)
        with self.assertRaises(core.ActionError):
            clocks.perform_action(repeat)
        self.play(clocks, self.skill(owner, native, cells=south))
        defender = clocks.get_unit(ward.unit_id)
        self.assertEqual((clock_source.current_mana, clock_source.get_skill(grant).uses_this_turn,
                          clock_source.get_skill(native).uses_this_turn, defender.current_hp,
                          defender.total_shields()), (0, 1, 1, 4, 0))

        def finish(world, action):
            source = self.assert_choice_double_pierce(world, owner, (first, second), action, grant, 1.5)
            self.assertEqual(source.get_skill(native).uses_this_turn, 0)
            self.advance(world, world.get_unit(striker.unit_id))
            world.perform_action(incoming)
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, wall)
            self.assertEqual((source.current_mana, world.get_unit(fragile.unit_id).current_hp), (0.5, 0.25))
            self.advance(world, source)
            self.assertTrue(source.get_skill(grant).can_use(world, source, repeat)[0])
            return dict(kills=2, fee=0, mana_after_wall=0.5, ally_hp=0.25, separate_counters=True,
                        free_slot_renewed_on_own_turn=True)

        self.compare_active(board, free, finish, actual_team_bond=bond, paid_control_defeats_ally=True)

    def standard_fly_leap_moves_the_aftershock_origin_and_opens_range_four_attack(self):
        owner = create_hero('excel_r207', 1)
        blocker, fragile, occupied, victim, reserve = [create_hero('bard', side) for side in (1, 1, 1, 2, 2)]
        board = self.board([(owner, 4, 5), (blocker, 5, 5), (fragile, 2, 5), (occupied, 4, 8),
                            (victim, 11, 5), (reserve, 14, 8)], (owner, victim, reserve))
        owner.current_mana, fragile.current_hp, fragile.max_health = 1, 0.25, 4
        blocker.current_hp = blocker.max_health = 8
        occupied.current_hp = occupied.max_health = 8
        victim.current_hp, victim.base_stats.defense = 0.5, 4
        victim.current_mana = reserve.current_mana = 0
        board.blocked_cells.update((x, y) for x in range(2, 11) for y in (4, 6))
        code = 'fly_leap'
        hand = self.skill(owner, code, x=7, y=5)
        back = self.skill(owner, code, x=4, y=5)
        bad_actions = [self.move(owner, 7, 5), self.strike(owner, victim)]
        bad_actions.extend(self.skill(owner, code, x=x, y=y) for x, y in ((6, 5), (8, 5), (7, 3), (4, 8)))
        for invalid in bad_actions:
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        self.assertEqual((owner.position, owner.current_mana), (Position(4, 5), 1))
        self.save_board(board, owner, '恰三格越过友军进真实四格普攻线，飞跃的余波从落点开始，原地残血盟友保命。')

        def finish(world, command):
            source, friend, helper, target = (world.get_unit(unit.unit_id)
                                               for unit in (owner, fragile, blocker, victim))
            self.assertIsNotNone(command)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', code, source.unit_id))
            self.play(world, command)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used,
                              source.get_skill(code).uses_this_turn, friend.current_hp, helper.current_hp),
                             (Position(7, 5), 0, 0, 1, 0.25, 7.5))
            self.play(world, self.strike(source, target))
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((friend.current_hp, helper.current_hp, source.attacks_used), (0.25, 7, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(back)
            self.advance(world, source)
            self.assertTrue(source.get_skill(code).can_use(world, source, back)[0])
            return dict(landing=source.position.to_dict(), fee=1, attack_reached_range_four=True,
                        ally_hp=0.25, fly_leap_did_not_spend_normal_move=True, repeat_denied=True)

        self.compare_active(board, hand, finish, rejected_opening_commands=bad_actions)
