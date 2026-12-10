"""R214 native Protection, Fly Leap and real Sword grant in complete Standard play."""

from types import SimpleNamespace

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.rooms import ai
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class YuanosukeCommonChoices(LucunChoices):
    @staticmethod
    def arc(actor, target, direction):
        return dict(type='attack', unit_id=actor.unit_id, choice_code=direction,
                    target_unit_id=target.unit_id, **target.position.to_dict())

    def standard_protection_survives_two_ranged_hits_when_native_evasion_cannot_move(self):
        owner = create_hero('excel_r214', 1)
        enemy, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (enemy, 9, 5), (reserve, 14, 9)], (enemy, owner, reserve))
        board.blocked_cells.update((cell.x, cell.y) for cell in board.neighbors(owner.position))
        owner.current_hp, owner.current_mana = 0.25, 1
        enemy.current_mana, enemy.base_stats.attack, enemy.base_attack_actions_per_turn = 0, 8, 2
        incoming = self.strike(enemy, owner)
        board.perform_action(incoming)
        window = board.pending_chain
        self.assertIsNotNone(window)
        self.assertEqual((window.current_unit_id(), window.queued_action.target_unit_ids, window.queued_action.speed),
                         (owner.unit_id, [owner.unit_id], 1))
        self.assertEqual([(option.action_code, option.chain_speed) for option in window.options_by_unit[owner.unit_id]],
                         [('protection', 2)])
        self.assertFalse(owner.get_skill('evasion').evade_cells(board, owner))
        hand = dict(type='chain_react', unit_id=owner.unit_id, action_code='protection', target_unit_ids=[owner.unit_id])
        self.save_board(board, owner, '30单位真连锁。地形封住猿之助各个回避落点，1/4血受远方致命普攻，收费保护可挡同一敌人两击。')
        doomed = self.restore()
        self.settle(doomed)
        self.assertNotIn(owner.unit_id, doomed.units)

        def finish(world, payload):
            source = world.get_unit(owner.unit_id)
            self.assertIsNotNone(payload)
            self.assertEqual(payload.get('action_code'), 'protection')
            self.play(world, payload)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 1))
            self.play(world, incoming)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 0))
            return dict(real_hp=source.current_hp, remaining_mana=source.current_mana,
                        shields_after_second=source.total_shields(), real_enemy_attacks=world.get_unit(enemy.unit_id).attacks_used)

        expected = finish(board, hand)
        self.assertEqual(expected['real_enemy_attacks'], 2)
        trial = self.restore()
        reactor = trial.get_unit(owner.unit_id)
        options = trial.reaction_snapshot_for(reactor)['actions']
        choice = ai.choose_chain_reaction(trial, reactor, options, 'standard')
        self.evidence(manual=hand, manual_result=expected, direct_skip_died=True, options=options, standard=choice)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, direct_skip_died=True, options=options,
                      standard=choice, standard_result=actual)
        self.assertEqual(actual, expected)

    def standard_paid_fly_leap_opens_a_lethal_arc_when_walking_and_wind_cannot(self):
        owner, blocker = [create_hero(code, 1) for code in ('excel_r214', 'bard')]
        victim, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (blocker, 7, 5), (victim, 9, 6), (reserve, 14, 10)],
                           (owner, victim, reserve, blocker))
        board.blocked_cells.update({(7, row) for row in range(1, 10) if row != 5})
        board.blocked_cells.add((9, 5))
        owner.current_mana = 1
        victim.current_hp, victim.current_mana, victim.base_stats.defense, victim.magic_immunity = 0.5, 0, 4, True
        destination = Position(8, 5)
        hand = self.skill(owner, 'fly_leap', **destination.to_dict())
        attack = self.arc(owner, victim, 'down_right')
        self.assertNotIn(victim.unit_id, board.basic_attack_target_ids_for_payload(owner))
        self.assertNotIn(victim.unit_id, owner.get_skill('wind_demon_cut').preview(board, owner)['target_unit_ids'])
        self.assertNotIn(victim.unit_id, owner.get_skill('thorn_cut').preview(board, owner)['target_unit_ids'])
        self.assertEqual(board.find_path(owner, destination, max_distance=3, exact_distance=3,
                                         straight_only=True, ignore_units=True),
                         [Position(x, 5) for x in (5, 6, 7, 8)])
        self.save_board(board, owner, '同行盟友封住四步内唯一能通过的格。风魔四步路与蔷薇均无法命中唯一近敌，1魔飞跃跨过盟友后可用弧形普攻击杀。')
        grounded = self.restore()
        for denied in (dict(type='move', unit_id=owner.unit_id, **destination.to_dict()), attack):
            with self.assertRaises(core.ActionError):
                grounded.perform_action(denied)
        self.assertEqual(grounded.get_unit(owner.unit_id).current_mana, 1)

        def finish(world, action):
            source, ally = (world.get_unit(unit.unit_id) for unit in (owner, blocker))
            before = ally.current_hp, ally.position
            self.assertEqual(action.get('skill_code'), 'fly_leap')
            self.play(world, action)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used),
                             (destination, 0, 0))
            self.assertEqual(world.build_queued_action(attack).target_unit_ids, [victim.unit_id])
            self.play(world, attack)
            self.assertEqual((ally.current_hp, ally.position), before)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual(source.attacks_used, 1)
            return dict(landing=source.position.to_dict(), actual_native_arc=attack, real_kill=True,
                        cost=1, ordinary_move_spent=0, passed_ally_unharmed=True)

        self.compare_active(board, owner, hand, finish, actual_walk_and_premature_attack_refused=True)

    def standard_uses_real_granted_sword_pierce_to_kill_both_at_zero_mana(self):
        owner = create_hero('excel_r214', 1)
        swords = [create_hero(code, 1) for code in ('excel_r047', 'excel_r055')]
        first, second, spare, reserve = [create_hero('bard', 2) for _ in range(4)]
        board = self.board([(owner, 5, 5), (swords[0], 10, 9), (swords[1], 12, 9),
                            (first, 6, 5), (second, 7, 5), (spare, 5, 7), (reserve, 14, 8)],
                           (owner, first, second, spare, reserve, *swords))
        team = [owner, *swords]
        catalog = {unit.hero_code: {key: getattr(unit, key) for key in ('role', 'attribute', 'race')} for unit in team}
        roster = [SimpleNamespace(code=unit.hero_code) for unit in team]

        def sword_row(members):
            return next(row for row in synergy_counts(members, catalog)
                        if (row['category'], row['name']) == ('role', '剑士'))

        below, active = sword_row(roster[:-1]), sword_row(roster)
        self.assertEqual((below['count'], below['tier'], active['count'], active['tier']), (2, 0, 3, 1))
        grant = 'chess_synergy_pierce'
        self.assertNotIn(grant, owner.skill_map())
        self.assertNotIn('pierce', owner.skill_map())
        field = SynergyField({1: [active]})
        board.add_field_effect(field)
        field.apply_initial(board)
        self.assertNotIn(grant, first.skill_map())
        self.assertNotIn('pierce', owner.skill_map())
        owner.current_mana = 0
        for foe in (first, second):
            foe.current_hp, foe.current_mana, foe.base_stats.defense = 1, 0, 3
            foe.physical_immunity = foe.magic_immunity = True
        spare.current_mana, reserve.current_mana = 0, 0
        hand = self.skill(owner, grant, cells=[first.position.to_dict(), second.position.to_dict()])
        other = self.skill(owner, grant, cells=[dict(x=5, y=6), spare.position.to_dict()])
        self.assertEqual(owner.get_skill(grant).mana_cost_for_payload(board, owner, hand), 0)
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [first.unit_id, second.unit_id])
        self.save_board(board, owner, '三名真剑士触发羁绊。猿之助零魔，两个一血物免魔免敌能被不减威的免费穿刺同杀，减威蔷薇只能各伤半血。')

        ordinary = self.restore()
        self.play(ordinary, self.arc(owner, first, 'right'))
        self.assertEqual([ordinary.get_unit(foe.unit_id).current_hp for foe in (first, second)], [1, 1])
        thorn = self.restore()
        lower_power = self.skill(owner, 'thorn_cut', cells=[dict(x=x, y=5) for x in (6, 7, 8, 9)])
        self.play(thorn, lower_power)
        self.assertEqual([thorn.get_unit(foe.unit_id).current_hp for foe in (first, second)], [0.5, 0.5])

        def finish(world, action):
            source = world.get_unit(owner.unit_id)
            self.assertEqual(action.get('skill_code'), grant)
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(foe.unit_id not in world.units for foe in (first, second)))
            skill = source.get_skill(grant)
            self.assertEqual((source.current_mana, source.attacks_used, skill.uses_this_turn), (0, 0, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(other)
            return dict(real_kills=2, fee=0, real_magic_immunity_bypassed=True, repeat_rejected=True)

        self.compare_active(board, owner, hand, finish, true_sword_tier=active,
                            actual_thorn_control=lower_power, actual_thorn_remaining_hp=[0.5, 0.5],
                            ordinary_attack_hurt_neither=True)

