"""R205 native support, recovery and mobility play under complete standard AI."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_magic_dragon_choices import MagicDragonChoices, Position, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class MagicDragonCommon(MagicDragonChoices):
    @staticmethod
    def wall(owner, *recipients):
        return dict(type='chain_react', unit_id=owner.unit_id, action_code='light_wall',
                    target_unit_ids=[unit.unit_id for unit in recipients])

    def compare_active(self, board, hand, settle, **context):
        expected = settle(board, hand)
        trial = self.restore()
        selected = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, standard=selected, **context)
        actual = settle(trial, selected)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=selected, standard_result=actual, **context)

    def standard_add_mana_funds_a_real_ally_skill_without_wasting_own_magic(self):
        owner, ally, full, enemy = (create_hero(code, side) for code, side in
                                  (('excel_r205', 1), ('excel_r204', 1), ('bard', 1), ('bard', 2)))
        board = self.board([(owner, 5, 5), (ally, 9, 5), (full, 5, 7), (enemy, 14, 8)],
                           (owner, ally, enemy, full))
        owner.current_mana, owner.cannot_move = 1, True
        ally.current_mana = 0
        full.current_mana = full.max_mana()
        enemy.current_mana = 0
        self.play(board, self.skill(owner, 'dragon_mark'))
        owner.current_mana = 1
        mana = self.skill(owner, 'add_mana', target_unit_id=ally.unit_id)
        haste = self.skill(ally, 'shensu')
        self.assertTrue(board.unit_target_in_range_and_line(owner, ally, 4))
        self.assertFalse(owner.get_skill('fly_leap').can_use(board, owner)[0])
        self.save_board(board, owner, '4格友方没魔。加魔实际给1魔并付1魔，满魔友方没有收益；下一格可真实付神速。')

        denied = self.restore()
        unfunded = denied.get_unit(ally.unit_id)
        self.advance(denied, unfunded)
        self.assertEqual(unfunded.current_mana, 0)
        with self.assertRaises(core.ActionError):
            denied.perform_action(haste)

        def finish(world, command):
            source, allycopy = world.get_unit(owner.unit_id), world.get_unit(ally.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('target_unit_id')),
                             ('skill', 'add_mana', allycopy.unit_id))
            self.play(world, command)
            self.assertEqual((source.current_mana, allycopy.current_mana), (0, 1))
            self.advance(world, allycopy)
            self.play(world, haste)
            self.assertEqual((allycopy.current_mana, allycopy.has_status('神速')), (0, True))
            return dict(transferred=1, caster_paid=1, ally_skill_paid=1)

        self.compare_active(board, mana, finish, no_mana_alternative_rejected=True)

    def standard_drain_funds_a_real_light_wall_against_the_next_lethal_enemy_attack(self):
        owner = create_hero('excel_r205', 1)
        ally, funded, empty, distant = (create_hero('bard', side) for side in (1, 2, 2, 2))
        board = self.board([(owner, 5, 5), (ally, 4, 5), (funded, 1, 5), (empty, 9, 5), (distant, 0, 5)],
                           (owner, funded, ally, empty, distant))
        owner.current_mana, owner.cannot_move = 0, True
        owner.cannot_attack = True
        ally.current_hp, ally.current_mana = 0.25, 0
        funded.current_mana, empty.current_mana, distant.current_mana = 2, 0, 3
        funded.base_stats.attack, funded.base_stats.attack_range = 8, 4
        for unit in (funded, empty, distant):
            unit.current_hp = unit.max_health = 6
            unit.base_stats.defense = 8
        board.blocked_cells.update((x, y) for x in (4, 5, 6) for y in (4, 5, 6)
                                   if (x, y) not in {(4, 5), (5, 5)})
        self.assertFalse(owner.get_skill('dragon_plush').can_use(board, owner)[0])
        drain = self.skill(owner, 'drain_mana', target_unit_id=funded.unit_id)
        outside = self.skill(owner, 'drain_mana', target_unit_id=distant.unit_id)
        with self.assertRaises(core.ActionError):
            board.perform_action(outside)
        self.save_board(board, owner, '4格持魔敌可真吸一魔，用于下一个真实敌轮光墙。5格目标不可声明。')

        unfunded = self.restore()
        attacker, target = unfunded.get_unit(funded.unit_id), unfunded.get_unit(ally.unit_id)
        self.advance(unfunded, attacker)
        self.play(unfunded, self.strike(attacker, target))
        self.assertNotIn(ally.unit_id, unfunded.units)

        def finish(world, choice):
            source, foe, friend = (world.get_unit(unit.unit_id) for unit in (owner, funded, ally))
            self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('target_unit_id')),
                             ('skill', 'drain_mana', foe.unit_id))
            self.play(world, choice)
            self.assertEqual((source.current_mana, foe.current_mana, source.get_skill('drain_mana').uses_this_turn),
                             (1, 1, 1))
            self.assertFalse(source.get_skill('drain_mana').can_use(world, source, drain)[0])
            self.advance(world, foe)
            world.perform_action(self.strike(foe, friend))
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, self.wall(source, friend))
            self.assertEqual((source.current_mana, friend.current_hp, friend.total_shields()), (0, 0.25, 0))
            return dict(transferred=1, real_light_wall_protected=True, ally_hp=0.25)

        self.compare_active(board, drain, finish, ally_defeated_without_funding=True)

    def standard_light_wall_pays_each_of_two_real_targets_and_saves_both(self):
        owner, first, second, bystander, enemy = (create_hero(code, side) for code, side in
                                                  (('excel_r205', 1), ('bard', 1), ('bard', 1),
                                                   ('bard', 1), ('excel_r201', 2)))
        board = self.board([(owner, 4, 5), (first, 6, 5), (second, 7, 5), (bystander, 4, 6), (enemy, 8, 5)],
                           (enemy, owner, first, second))
        owner.current_mana, enemy.current_mana, enemy.base_stats.attack = 2, 1.5, 8
        for unit in (first, second, bystander):
            unit.current_hp, unit.current_mana = 0.25, 0
        incoming = self.skill(enemy, 'pierce', cells=[dict(x=x, y=5) for x in (7, 6)])
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertCountEqual(board.pending_chain.queued_action.target_unit_ids, [first.unit_id, second.unit_id])
        self.assertEqual(owner.get_skill('light_wall').chain_speed, 2)
        hand = self.wall(owner, first, second)
        with self.assertRaises(core.ActionError):
            board.perform_action(self.wall(owner, first, bystander))
        self.assertEqual(owner.current_mana, 2)
        self.save_board(board, owner, '真实穿刺只涉及两名己方，魔星可按每人1魔选两人，不能选未受击旁观者。')

        skip = self.restore()
        self.settle(skip)
        self.assertTrue(all(unit.unit_id not in skip.units for unit in (first, second)))

        def finish(world, action):
            source, a, b = (world.get_unit(unit.unit_id) for unit in (owner, first, second))
            self.assertEqual(action.get('action_code'), 'light_wall')
            self.assertCountEqual(action.get('target_unit_ids'), [a.unit_id, b.unit_id])
            wall, cpu = perf_counter(), process_time()
            self.play(world, action)
            elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
            self.assertEqual((source.current_mana, a.current_hp, b.current_hp, a.total_shields(), b.total_shields()),
                             (0, 0.25, 0.25, 0, 0))
            self.assertEqual(world.get_unit(bystander.unit_id).current_hp, 0.25)
            return dict(two_survivors=True, actual_fee=2, leftover_shields=0), elapsed

        expected, _ = finish(board, hand)
        trial = self.restore()
        source = trial.get_unit(owner.unit_id)
        choices = trial.reaction_snapshot_for(source)['actions']
        chosen = ai.choose_chain_reaction(trial, source, choices, 'standard')
        self.evidence(incoming=incoming, manual=hand, standard=chosen, skip_defeats_two=True)
        self.assertIsNotNone(chosen)
        actual, elapsed = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(incoming=incoming, manual=hand, standard=chosen, standard_result=actual, skip_defeats_two=True)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(choices), choice=chosen, samples_wall_cpu_ms=[elapsed],
                    verified_components=['light_wall'], selection='正式穿刺连锁，两名实际受体各获一盾'))

    def standard_fly_leap_crosses_an_ally_and_opens_a_four_cell_ranged_kill(self):
        owner = create_hero('excel_r205', 1)
        ally, foe, reserve = (create_hero('bard', side) for side in (1, 2, 2))
        board = self.board([(owner, 4, 5), (ally, 5, 5), (foe, 11, 5), (reserve, 14, 8)],
                           (owner, foe, reserve, ally))
        owner.current_mana, ally.current_mana = 1, ally.max_mana()
        foe.current_hp, foe.current_mana, foe.base_stats.defense = 0.25, 0, 4
        reserve.current_mana = 0
        board.blocked_cells.update((x, y) for x in range(2, 11) for y in (4, 6))
        hand = self.skill(owner, 'fly_leap', x=7, y=5)
        for rejected in (self.move(owner, 7, 5), self.skill(owner, 'fly_leap', x=6, y=5),
                         self.skill(owner, 'fly_leap', x=8, y=5), self.strike(owner, foe)):
            with self.assertRaises(core.ActionError):
                board.perform_action(rejected)
        self.save_board(board, owner, '普通移动被队友堵住。恰三格飞跃越友军，随后正式打范4远方残血目标。')

        def finish(world, command):
            source, target = world.get_unit(owner.unit_id), world.get_unit(foe.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('unit_id')),
                             ('skill', 'fly_leap', source.unit_id))
            summons = source.get_skill('dragon_plush')
            self.assertEqual(summons._free_kind(world, source), 'stationary')
            self.play(world, command)
            self.assertEqual((source.position, source.current_mana, source.get_skill('fly_leap').uses_this_turn),
                             (Position(7, 5), 0, 1))
            self.assertEqual(summons._free_kind(world, source), 'periodic')
            source.gain_mana(1)
            self.assertFalse(source.get_skill('fly_leap').can_use(world, source, self.skill(source, 'fly_leap', x=4, y=5))[0])
            self.play(world, self.strike(source, target))
            self.assertNotIn(foe.unit_id, world.units)
            return dict(landed=source.position.to_dict(), lost_stationary_free=True, kept_periodic_free=True,
                        defeated=foe.unit_id)

        self.compare_active(board, hand, finish)
