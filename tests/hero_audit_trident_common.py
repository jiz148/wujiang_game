"""R210 native common and actual Sword-granted choices in full Standard."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_trident_choices import Position, TridentChoices, core, create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class TridentCommon(TridentChoices):
    @staticmethod
    def protection(actor):
        return dict(type='chain_react', unit_id=actor.unit_id, action_code='protection',
                    target_unit_ids=[actor.unit_id])

    def spend_laugh_tails(self, board, source):
        message = self.actual_laugh(board, source, self.skill(source, 'heated_laugh'), 0)
        self.assertIn('反面', message)

    def standard_harden_survives_real_attack_four_in_two_turns_and_then_expires(self):
        owner, enemy, healer, extra = [create_hero(code, side) for code, side in
                                       (('excel_r210', 1), ('bard', 2), ('bard', 1), ('bard', 1))]
        board = self.board([(owner, 5, 5), (enemy, 9, 5), (healer, 5, 2), (extra, 2, 5)],
                           (owner, enemy, healer, extra))
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(owner.position))
        owner.current_hp, owner.max_health, owner.current_mana = 0.75, 4, 1
        enemy.base_stats.attack, enemy.current_mana = 4, 0
        healer.current_mana = extra.current_mana = 2
        self.spend_laugh_tails(board, owner)
        self.assertEqual((owner.stat('defense'), enemy.stat('attack'), owner.current_mana), (3, 4, 1))
        hand = self.skill(owner, 'harden')
        hit = self.strike(enemy, owner)
        self.save_board(board, owner, '真实4攻威胁0.75血的守3杏村。变硬1魔使守到4，经过两个实际敌轮后第三轮恢复原守。')

        lost = self.restore()
        self.advance(lost, lost.get_unit(enemy.unit_id))
        self.play(lost, hit)
        self.assertNotIn(owner.unit_id, lost.units)

        def settle(world, command):
            source, threat, support, extra_support = [world.get_unit(unit.unit_id) for unit in (owner, enemy, healer, extra)]
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('skill_code')),
                             ('skill', source.unit_id, 'harden'))
            self.play(world, command)
            self.assertEqual((source.stat('defense'), source.current_mana, source.get_status('变硬').duration),
                             (4, 0, 2))
            self.advance(world, threat)
            self.play(world, hit)
            self.assertEqual(source.current_hp, 0.25)
            for medic in (support, extra_support):
                self.advance(world, medic)
                self.play(world, self.skill(medic, 'heal', target_unit_id=source.unit_id))
            self.assertEqual(source.current_hp, 0.75)
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬').duration), (4, 1))
            self.advance(world, threat)
            self.play(world, hit)
            self.assertEqual(source.current_hp, 0.25)
            self.advance(world, source)
            self.assertEqual(source.stat('defense'), 3)
            self.assertIsNone(source.get_status('变硬'))
            self.advance(world, threat)
            self.play(world, hit)
            self.assertNotIn(source.unit_id, world.units)
            return dict(unguarded_control_lost=True, two_hardened_hits=[0.5, 0.5],
                        actual_heal_between=0.5, expired_third_hit_lethal=True, fee=1)

        self.compare_active(board, owner, hand, settle)

    def standard_protection_uses_two_shields_without_repaying_in_the_same_enemy_turn(self):
        owner = create_hero('excel_r210', 1)
        first, second = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (first, 9, 5), (second, 5, 9)], (first, second, owner))
        owner.current_hp, owner.current_mana = 0.25, 2
        first.base_attack_actions_per_turn = 2
        for enemy in (first, second):
            enemy.current_mana, enemy.base_stats.attack = 0, 8
        hand = self.protection(owner)
        hit = self.strike(first, owner)
        board.perform_action(hit)
        self.assertEqual((board.pending_chain.current_unit_id(), board.pending_chain.queued_action.speed),
                         (owner.unit_id, 1))
        options = board.pending_chain.options_by_unit[owner.unit_id]
        self.assertIn(('protection', 2), {(option.action_code, option.chain_speed) for option in options})
        self.save_board(board, owner, '四格致命远射打开真速度2保护响应。两层挡同一敌轮两击，换另一敌轮可再付，余盾随后清空。')

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)

        third = self.restore()
        third_target, original_shooter = [third.get_unit(unit.unit_id) for unit in (owner, first)]
        original_shooter.base_attack_actions_per_turn = 3
        self.play(third, hand)
        self.play(third, hit)
        self.assertEqual((third_target.current_hp, third_target.current_mana, third_target.total_shields(),
                          original_shooter.attacks_used), (0.25, 1, 0, 2))
        third.perform_action(hit)
        third_options = third.reaction_snapshot_for(third_target)['actions'] if third.pending_chain else []
        self.assertNotIn('protection', {option['action_code'] for option in third_options})
        self.settle(third)
        self.assertEqual(original_shooter.attacks_used, 3)
        self.assertNotIn(owner.unit_id, third.units)

        own_protection_rejects_ally = self.protection_excludes_ally_in_same_real_area()

        def settle(world, command):
            source, shooter, next_shooter = [world.get_unit(unit.unit_id) for unit in (owner, first, second)]
            self.assertIsNotNone(command)
            self.assertEqual((command.get('type'), command.get('unit_id'), command.get('action_code')),
                             ('chain_react', source.unit_id, 'protection'))
            self.play(world, command)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 1, 1))
            world.perform_action(self.strike(shooter, source))
            self.settle(world)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()),
                             (0.25, 1, 0))
            self.assertEqual(source.get_skill('protection').uses_this_turn, 1)
            self.advance(world, next_shooter)
            world.perform_action(self.strike(next_shooter, source))
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, hand)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 1))
            self.advance(world, source)
            self.assertEqual(source.total_shields(), 0)
            return dict(same_enemy_two_attacks_blocked=True, separate_turn_can_pay_again=True,
                        remaining_shield_expired=True, total_mana_paid=2)

        expected = settle(board, hand)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(source)['actions']
        wall, cpu = perf_counter(), process_time()
        decision = ai.choose_chain_reaction(trial, source, options, 'standard')
        sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=hand, manual_result=expected, standard=decision, skipped_died=True)
        actual = settle(trial, decision)
        self.evidence(manual=hand, manual_result=expected, standard=decision, standard_result=actual,
                      skipped_died=True, third_same_enemy_still_one_mana_but_no_reaction=True,
                      third_same_enemy_died=True, same_area=own_protection_rejects_ally)
        self.assertEqual(actual, expected)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(options), choice=decision, samples_wall_cpu_ms=[sample],
                    verified_components=['protection'], selection='标准应对四格致死普通攻击的速度2连锁选择'))

    def protection_excludes_ally_in_same_real_area(self):
        owner, friend, enemy = [create_hero(code, side) for code, side in
                                (('excel_r210', 1), ('bard', 1), ('excel_r210', 2))]
        board = self.board([(owner, 5, 5), (friend, 3, 6), (enemy, 3, 4)], (enemy, owner, friend))
        owner.current_hp, owner.current_mana = 0.25, 2
        friend.current_hp, friend.current_mana = 0.25, 0
        enemy.base_stats.attack, enemy.current_mana = 8, 0
        board.perform_action(self.strike(enemy, owner))
        self.assertCountEqual(board.pending_chain.queued_action.reaction_target_unit_ids,
                              [owner.unit_id, friend.unit_id])
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self_only = self.protection(owner)
        friendly_payload = self_only | {'target_unit_ids': [friend.unit_id]}
        with self.assertRaises(core.ActionError):
            board.perform_action(friendly_payload)
        self.assertEqual((owner.current_hp, owner.current_mana, friend.current_hp), (0.25, 2, 0.25))
        self.play(board, self_only)
        self.assertEqual((owner.current_hp, owner.current_mana, owner.total_shields()), (0.25, 1, 1))
        self.assertNotIn(friend.unit_id, board.units)
        return dict(owner_and_other_ally_both_declared=True, ally_only_rejected_with_mana=2,
                    protected_self_hp=0.25, unprotected_ally_died=True)

    def pierce_board(self, *, sword=False):
        owner = create_hero('excel_r210', 1)
        first, second, ward, striker = [create_hero('bard', 2) for _ in range(4)]
        swords = [create_hero('excel_r' + code, 1) for code in ('041', '047')] if sword else []
        pieces = [(owner, 5, 5), (first, 6, 5), (second, 7, 5), (ward, 5, 7), (striker, 9, 5)]
        pieces.extend((unit, 11 + index * 2, 8) for index, unit in enumerate(swords))
        board = self.board(pieces, (owner, striker, ward, first, second))
        native, grant = 'pierce', 'chess_synergy_pierce'
        self.assertIn(native, owner.skill_map())
        self.assertNotIn(grant, owner.skill_map())
        self.assertEqual(owner.role, '剑士')
        bond = None
        if sword:
            units = [owner, *swords]
            catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')}
                       for unit in units}
            lineup = [SimpleNamespace(code=unit.hero_code) for unit in units]

            def sword_row(members):
                return next(row for row in synergy_counts(members, catalog)
                            if (row['category'], row['name']) == ('role', '剑士'))

            below, bond = sword_row(lineup[:-1]), sword_row(lineup)
            self.assertEqual((below['count'], below['tier'], bond['count'], bond['tier']), (2, 0, 3, 1))
            effect = SynergyField({1: [bond]})
            board.add_field_effect(effect)
            effect.apply_initial(board)
            self.assertNotIn(grant, first.skill_map())
            self.assertEqual((owner.get_skill(grant).mana_cost, owner.get_skill(grant).max_uses_per_turn), (0, 1))
        owner.current_hp, owner.max_health, owner.current_mana, owner.cannot_move = 0.25, 4, 1.5, True
        closed = set(board.neighbors(owner.position)) - {first.position}
        board.blocked_cells.update((cell.x, cell.y) for cell in closed)
        board.blocked_cells.add((8, 5))
        self.spend_laugh_tails(board, owner)
        self.assertFalse(owner.get_skill('flame_charge').can_use(board, owner)[0])
        for foe in (first, second, ward, striker):
            foe.current_mana = 0
            foe.base_stats.defense = 4
        for foe in (first, second):
            foe.current_hp, foe.physical_immunity = 0.5, True
        ward.current_hp = ward.max_health = 4
        ward.shields = 3
        striker.base_stats.attack = 8
        for _ in range(2):
            self.play(board, self.strike(owner, first))
        self.assertEqual((owner.attacks_used, owner.current_hp, owner.current_mana,
                          first.current_hp, second.current_hp, ward.total_shields()),
                         (2, 0.25, 1.5, 0.5, 0.5, 1))
        return board, owner, first, second, ward, striker, bond

    def double_pierce(self, world, owner, prey, action, code, remaining):
        self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                         ('skill', owner.unit_id, code))
        self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [unit.unit_id for unit in prey])
        source = world.get_unit(owner.unit_id)
        self.play(world, action)
        self.assertTrue(all(unit.unit_id not in world.units for unit in prey))
        self.assertEqual((source.current_mana, source.attacks_used, source.get_skill(code).uses_this_turn),
                         (remaining, 2, 1))
        return source

    def standard_paid_pierce_kills_two_after_both_native_attacks_fail_against_physical_immunity(self):
        board, owner, first, second, ward, _, _ = self.pierce_board()
        native = 'pierce'
        hand = self.skill(owner, native, cells=[unit.position.to_dict() for unit in (first, second)])
        spare = self.skill(owner, native, cells=[dict(x=5, y=6), ward.position.to_dict()])
        self.assertEqual((owner.get_skill(native).mana_cost, owner.get_skill(native).max_uses_per_turn), (1.5, 2))
        self.save_board(board, owner, '两次真实宽域普攻用尽，物免双敌无伤。真人选格和标准均以1.5魔穿刺双杀。')

        clocks = self.restore()
        clock_source = clocks.get_unit(owner.unit_id)
        clock_source.gain_mana(1.5)
        self.double_pierce(clocks, owner, (first, second), hand, native, 1.5)
        self.play(clocks, spare)
        defender = clocks.get_unit(ward.unit_id)
        self.assertEqual((clock_source.current_mana, clock_source.get_skill(native).uses_this_turn,
                          defender.current_hp, defender.total_shields()), (0, 2, 4, 0))
        clock_source.gain_mana(1.5)
        with self.assertRaises(core.ActionError):
            clocks.perform_action(spare)
        self.advance(clocks, clock_source)
        self.assertTrue(clock_source.get_skill(native).can_use(clocks, clock_source, spare)[0])

        def settle(world, command):
            self.double_pierce(world, owner, (first, second), command, native, 0)
            return dict(paid=1.5, kills=2, prior_attacks_spent=2, shield_and_use_limit_controls_passed=True)

        self.compare_active(board, owner, hand, settle)

    def standard_free_sword_pierce_preserves_enough_mana_to_live_through_the_next_real_attack(self):
        board, owner, first, second, ward, striker, bond = self.pierce_board(sword=True)
        grant, native = 'chess_synergy_pierce', 'pierce'
        east = [unit.position.to_dict() for unit in (first, second)]
        south = [dict(x=5, y=6), ward.position.to_dict()]
        free, paid = self.skill(owner, grant, cells=east), self.skill(owner, native, cells=east)
        repeated = self.skill(owner, grant, cells=south)
        incoming = self.strike(striker, owner)
        self.save_board(board, owner, '杏村与两名真实队友提供三剑士。付费与免费同格双杀，唯免费留1魔保护下次远射。')

        paid_control = self.restore()
        self.double_pierce(paid_control, owner, (first, second), paid, native, 0)
        self.advance(paid_control, paid_control.get_unit(striker.unit_id))
        self.play(paid_control, incoming)
        self.assertNotIn(owner.unit_id, paid_control.units)

        clocks = self.restore()
        source = self.double_pierce(clocks, owner, (first, second), free, grant, 1.5)
        with self.assertRaises(core.ActionError):
            clocks.perform_action(repeated)
        self.play(clocks, self.skill(owner, native, cells=south))
        self.assertEqual((source.get_skill(grant).uses_this_turn, source.get_skill(native).uses_this_turn),
                         (1, 1))

        def settle(world, choice):
            source = self.double_pierce(world, owner, (first, second), choice, grant, 1.5)
            self.assertEqual(source.get_skill(native).uses_this_turn, 0)
            self.advance(world, world.get_unit(striker.unit_id))
            world.perform_action(incoming)
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, self.protection(source))
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0.5, 1))
            self.advance(world, source)
            self.assertTrue(source.get_skill(grant).can_use(world, source, repeated)[0])
            return dict(kills=2, fee=0, actual_protection_survives=True, mana_left=0.5,
                        independent_paid_clock=True, free_clock_resets=True)

        self.compare_active(board, owner, free, settle, real_bond=bond, equivalent_paid_control_died=True)
