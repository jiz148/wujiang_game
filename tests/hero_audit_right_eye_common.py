"""R209 exact-thirty Standard choices for native Protection, Shensu and both Pierces."""

from pathlib import Path
from time import perf_counter, process_time
from types import SimpleNamespace

from hero_audit_counter_boxer_choices import CounterBoxerChoices, Position, create_hero
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.prediction import prediction_observer
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField
from wujiang.tools.ai_stress import atomic_json


class RightEyeCommon(CounterBoxerChoices):
    def board(self, pieces, order):
        board = super().board(pieces, order)
        board.fast_ai_simulation = False
        return board

    def forecast_choice(self, board, owner):
        self.assertFalse(board.fast_ai_simulation)
        with prediction_observer((reports := []).append):
            wall, cpu = perf_counter(), process_time()
            choice = self.choose(board)
            sample = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        rows = [entry['actions'] for report in reports for entry in report['candidates']
                if entry['actor'] == owner.unit_id]
        return choice, rows[-1] if rows else [], sample

    def trigger(self, board, code, choice, candidates, sample, result):
        atomic_json(Path('trigger.json'), dict(
            requested_units=30, actual_units=len(board.all_units()), seed=self.audit_spec['seed'],
            candidates=candidates, choice=choice, samples_wall_cpu_ms=[sample],
            verified_components=[code], selection=result,
        ))

    def use_eye_now(self, board, owner, donor):
        # Consume the independent native scouting action on its live target so
        # the full Standard comparison is between genuinely available actions.
        self.play(board, self.skill(owner, 'kotaro_heaven_eye', target_unit_id=donor.unit_id))
        self.assertTrue(owner.has_status('天眼借特性'))

    def await_reactor(self, board, owner):
        for _ in range(len(board.all_units())):
            window = board.pending_chain
            self.assertIsNotNone(window)
            if window.current_unit_id() == owner.unit_id:
                return
            board.perform_action({'type': 'chain_skip'})
        self.fail('小十郎未进入这次动作的实际连锁顺序')

    def warm_two_parries(self, board, owner, enemy):
        for _ in range(2):
            board.perform_action(self.strike(enemy, owner))
            self.await_reactor(board, owner)
            self.assertIn('kotaro_parry', self.reaction_codes(board, owner))
            self.play(board, self.reaction(owner, 'kotaro_parry'))
        self.assertEqual(owner.get_skill('kotaro_parry').uses_in_enemy_turn, 2)

    @staticmethod
    def reaction_codes(board, owner):
        return {entry['action_code'] for entry in board.reaction_snapshot_for(owner)['actions']}

    @staticmethod
    def ranged_foe(enemy):
        enemy.base_attack_actions_per_turn = 4
        enemy.base_stats.attack, enemy.base_stats.attack_range, enemy.current_mana = 8, 4, 0

    def standard_protection_after_two_real_parries_saves_the_last_two_incoming_attacks(self):
        owner, first, second = (create_hero(code, team) for code, team in (
            ('excel_r209', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (first, 9, 5), (second, 5, 9)], (first, second, owner))
        owner.current_hp, owner.current_mana = 0.25, 2
        self.ranged_foe(first)
        self.ranged_foe(second)
        self.warm_two_parries(board, owner, first)
        hit = self.strike(first, owner)
        board.perform_action(hit)
        self.await_reactor(board, owner)
        self.assertIn('protection', self.reaction_codes(board, owner))
        self.assertEqual(owner.get_skill('protection').chain_speed, 2)
        self.assertFalse({'kotaro_parry', 'counter'} & self.reaction_codes(board, owner))
        self.save_board(board, owner, '30单位，敌方同一真实回合第三次远射；两个龙眼挡开已用，保护的两层盾救最后两击。')
        hand = self.reaction(owner, 'protection') | {'target_unit_ids': [owner.unit_id]}

        skipped = self.restore()
        self.settle(skipped)
        self.assertNotIn(owner.unit_id, skipped.units)
        wrong = next(unit for unit in board.player_units(1) if unit is not owner)
        with self.assertRaises(ActionError):
            board.perform_action(hand | {'target_unit_ids': [wrong.unit_id]})
        self.assertEqual(owner.current_mana, 2)

        def finish(world, choice):
            source, attacker, next_attacker = (world.get_unit(unit.unit_id) for unit in (owner, first, second))
            self.assertEqual(choice['action_code'], 'protection')
            self.play(world, choice)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                              source.get_skill('protection').uses_this_turn), (0.25, 1, 1, 1))
            world.perform_action(self.strike(attacker, source))
            self.assertNotIn('protection', self.reaction_codes(world, source))
            self.settle(world)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 1, 0))
            self.advance(world, next_attacker)
            world.perform_action(self.strike(next_attacker, source))
            self.await_reactor(world, source)
            self.assertIn('protection', self.reaction_codes(world, source))
            self.play(world, hand)
            self.assertEqual((source.current_mana, source.total_shields()), (0, 1))
            self.advance(world, source)
            self.assertEqual((source.current_hp, source.total_shields()), (0.25, 0))
            return dict(survived_three_threats=True, guard_refreshes_next_enemy_turn=True,
                        unused_layer_expires_at_attacker_turn_end=True, remaining_hp=0.25)

        expected = finish(board, hand)
        trial = self.restore()
        root = trial.get_unit(owner.unit_id)
        self.assertFalse(trial.fast_ai_simulation)
        options = trial.reaction_snapshot_for(root)['actions']
        wall, cpu = perf_counter(), process_time()
        choice = ai.choose_chain_reaction(trial, root, options, 'standard')
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=hand, expected=expected, standard=choice, skip_dies=True)
        self.assertIsNotNone(choice)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, expected=expected, standard=choice, actual=actual, skip_dies=True)
        self.trigger(trial, 'protection', choice, len(options), elapsed, '前两次挡开耗尽后，保护救下同轮最后两次致命远射')

    def standard_shensu_makes_a_real_six_step_move_and_opens_an_immediate_kill(self):
        owner, target, reserve = (create_hero(code, team) for code, team in (
            ('excel_r209', 1), ('bard', 2), ('excel_r088', 2)))
        origin, landing = Position(4, 5), Position(10, 5)
        board = self.board([(owner, origin.x, origin.y), (target, 11, 5), (reserve, 14, 9)],
                           (owner, target, reserve))
        owner.current_mana, target.current_mana, reserve.current_mana = 1, 0, 0
        target.current_hp, target.base_stats.defense = 0.25, 4
        self.use_eye_now(board, owner, reserve)
        board.blocked_cells.update((x, y) for x in range(3, 13) for y in (4, 6))
        haste = self.skill(owner, 'shensu')
        move = dict(type='move', unit_id=owner.unit_id, **landing.to_dict())
        with self.assertRaises(ActionError):
            board.perform_action(move)
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(owner, 'kotaro_one_heart_blade', target_unit_id=target.unit_id))
        self.save_board(board, owner, '30单位狭直走廊，6格落点进残血敌人范1，普通速3和当前一心一刀均不可达。')

        def finish(world, choice):
            source, victim = (world.get_unit(unit.unit_id) for unit in (owner, target))
            self.assertEqual(choice.get('skill_code'), 'shensu')
            self.play(world, choice)
            self.assertEqual((source.current_mana, source.position, source.normal_move_distance()), (0, origin, 6))
            source.gain_mana(1)
            with self.assertRaises(ActionError):
                world.perform_action(haste)
            self.play(world, move)
            self.assertEqual((source.position, source.normal_move_distance(), source.normal_move_actions_used),
                             (landing, 3, 1))
            self.play(world, self.strike(source, victim))
            self.assertNotIn(victim.unit_id, world.units)
            return dict(landing=landing.to_dict(), kills=1, extra_distance=3, same_turn_second_use_denied=True)

        expected = finish(board, haste)
        trial = self.restore()
        choice, rows, sample = self.forecast_choice(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=haste, expected=expected, standard=choice, ordered=rows)
        self.assertIsNotNone(choice)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=haste, expected=expected, standard=choice, actual=actual, ordered=rows)
        self.trigger(trial, 'shensu', choice, len(rows), sample, '神速实际增加3格，以六格普通移动走入范1击破敌人')

    def pierce_fixture(self, *, sword):
        owner = create_hero('excel_r209', 1)
        first, second, ward, shooter = [create_hero('bard', 2) for _ in range(4)]
        witness = create_hero('excel_r088', 2)
        swords = [create_hero('excel_r' + n, 1) for n in ('041', '047', '055')] if sword else []
        pieces = [(owner, 5, 5), (first, 4, 5), (second, 3, 5), (ward, 5, 7),
                  (witness, 6, 5), (shooter, 9, 5)]
        pieces.extend((body, 10 + index * 2, 8) for index, body in enumerate(swords))
        board = self.board(pieces, (owner, shooter, ward, first, second, witness))
        owner.current_hp, owner.current_mana, owner.cannot_move = 0.25, 1.5 if sword else 3, True
        for body in (first, second, ward, witness, shooter):
            body.current_mana, body.base_stats.defense = 0, 4
        for target in (first, second, witness):
            target.physical_immunity = True
        first.current_hp = second.current_hp = 0.25
        ward.current_hp = ward.max_health = 4
        ward.shields, witness.shields = 1, 1
        self.ranged_foe(shooter)
        self.use_eye_now(board, owner, witness)
        self.play(board, self.skill(owner, 'kotaro_one_heart_blade', target_unit_id=witness.unit_id))
        self.assertFalse(owner.get_skill('kotaro_one_heart_blade').can_use(board, owner)[0])
        self.assertEqual(witness.total_shields(), 0)
        native, grant = 'pierce', 'chess_synergy_pierce'
        self.assertNotIn(grant, owner.skill_map())
        bond = None
        if sword:
            team = [owner, *swords]
            catalog = {body.hero_code: {key: getattr(body, key) for key in ('role', 'attribute', 'race')}
                       for body in team}
            members = [SimpleNamespace(code=body.hero_code) for body in team]

            def sword_tier(lineup):
                return next(row for row in synergy_counts(lineup, catalog)
                            if (row['category'], row['name']) == ('role', '剑士'))

            insufficient, bond = sword_tier(members[:-1]), sword_tier(members)
            self.assertEqual((insufficient['count'], insufficient['tier'], bond['count'], bond['tier']), (2, 0, 3, 1))
            field = SynergyField({1: [bond]})
            board.add_field_effect(field)
            field.apply_initial(board)
            self.assertNotIn(grant, first.skill_map())
            self.assertEqual((owner.get_skill(grant).mana_cost, owner.get_skill(grant).max_uses_per_turn), (0, 1))
        self.assertEqual((owner.get_skill(native).mana_cost, owner.get_skill(native).max_uses_per_turn), (1.5, 2))
        west = [body.position.to_dict() for body in (first, second)]
        south = [dict(x=5, y=6), ward.position.to_dict()]
        paid = self.skill(owner, native, cells=west)
        self.assertCountEqual(board.build_queued_action(paid).target_unit_ids, [first.unit_id, second.unit_id])
        return board, owner, first, second, ward, shooter, bond, west, south

    def double_kill(self, world, owner, opponents, choice, code, mana):
        source = world.get_unit(owner.unit_id)
        self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('unit_id')),
                         ('skill', code, source.unit_id))
        self.assertCountEqual(world.build_queued_action(choice).target_unit_ids, [body.unit_id for body in opponents])
        self.play(world, choice)
        self.assertTrue(all(body.unit_id not in world.units for body in opponents))
        self.assertEqual((source.current_mana, source.current_hp, source.attacks_used,
                          source.get_skill(code).uses_this_turn), (mana, 0.25, 0, 1))
        return source

    def standard_paid_pierce_real_double_kill_shield_consumption_and_two_use_cap(self):
        board, owner, first, second, ward, _, _, west, south = self.pierce_fixture(sword=False)
        code = 'pierce'
        hand, shield = (self.skill(owner, code, cells=cells) for cells in (west, south))
        with self.assertRaises(ActionError):
            board.perform_action(self.strike(owner, second))
        self.save_board(board, owner, '30单位，实际施放过一心一刀，双物免残敌只能由连续两格付费穿刺同击。')
        control = self.restore()
        self.play(control, self.strike(owner, first))
        self.assertEqual(control.get_unit(first.unit_id).current_hp, 0.25)

        def finish(world, choice):
            source = self.double_kill(world, owner, (first, second), choice, code, 1.5)
            witness = world.get_unit(ward.unit_id)
            self.play(world, shield)
            self.assertEqual((source.current_mana, witness.current_hp, witness.total_shields(),
                              source.get_skill(code).uses_this_turn), (0, 4, 0, 2))
            source.gain_mana(1.5)
            with self.assertRaises(ActionError):
                world.perform_action(shield)
            self.advance(world, source)
            self.play(world, shield)
            self.assertEqual((source.current_mana, witness.current_hp, source.get_skill(code).uses_this_turn),
                             (0, 3.75, 1))
            return dict(kills=2, fee=1.5, ordinary_shield_absorbs_damage=True, capped_at_two_and_renews=True)

        expected = finish(board, hand)
        trial = self.restore()
        choice, rows, sample = self.forecast_choice(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, expected=expected, standard=choice, ordered=rows)
        self.assertIsNotNone(choice)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, expected=expected, standard=choice, actual=actual, ordered=rows)
        self.trigger(trial, code, choice, len(rows), sample, '付1.5魔实际击破两名普通攻击无法同杀的物免敌军')

    def standard_free_sword_pierce_keeps_mana_for_real_protection_after_two_parries(self):
        board, owner, first, second, ward, shooter, bond, west, south = self.pierce_fixture(sword=True)
        native, grant = 'pierce', 'chess_synergy_pierce'
        hand, paid = (self.skill(owner, code, cells=west) for code in (grant, native))
        free_other, paid_other = (self.skill(owner, code, cells=south) for code in (grant, native))
        self.save_board(board, owner, '30单位，三名真实剑士激活0费穿刺，免费与付费同杀两敌，余魔决定后续第三次远射能否存活。')
        doomed = self.restore()
        source = self.double_kill(doomed, owner, (first, second), paid, native, 0)
        foe = doomed.get_unit(shooter.unit_id)
        self.advance(doomed, foe)
        self.warm_two_parries(doomed, source, foe)
        self.play(doomed, self.strike(foe, source))
        self.assertNotIn(source.unit_id, doomed.units)

        clocks = self.restore()
        counted = self.double_kill(clocks, owner, (first, second), hand, grant, 1.5)
        with self.assertRaises(ActionError):
            clocks.perform_action(free_other)
        self.play(clocks, paid_other)
        guard = clocks.get_unit(ward.unit_id)
        self.assertEqual((counted.current_mana, counted.get_skill(grant).uses_this_turn,
                          counted.get_skill(native).uses_this_turn, guard.current_hp, guard.total_shields()),
                         (0, 1, 1, 4, 0))

        def finish(world, choice):
            root = self.double_kill(world, owner, (first, second), choice, grant, 1.5)
            attacker = world.get_unit(shooter.unit_id)
            self.advance(world, attacker)
            self.warm_two_parries(world, root, attacker)
            world.perform_action(self.strike(attacker, root))
            self.await_reactor(world, root)
            self.assertIn('protection', self.reaction_codes(world, root))
            self.play(world, self.reaction(root, 'protection') | {'target_unit_ids': [root.unit_id]})
            self.assertEqual((root.current_hp, root.current_mana, root.total_shields()), (0.25, 0.5, 1))
            self.advance(world, root)
            self.assertTrue(root.get_skill(grant).can_use(world, root, free_other)[0])
            return dict(kills=2, mana_preserved=1.5, actually_survived_due_to_protection=True,
                        paid_free_independent=True, free_refreshes_next_owner_turn=True)

        expected = finish(board, hand)
        trial = self.restore()
        choice, rows, sample = self.forecast_choice(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=hand, expected=expected, standard=choice, ordered=rows, sword=bond, paid_branch_dies=True)
        self.assertIsNotNone(choice)
        actual = finish(trial, choice)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, expected=expected, standard=choice, actual=actual, ordered=rows,
                      sword=bond, paid_branch_dies=True)
        self.trigger(trial, grant, choice, len(rows), sample, '三名剑士同羁绊供零费双杀，留下真保护的魔量')
