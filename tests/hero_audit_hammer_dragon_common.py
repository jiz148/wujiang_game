"""Three signed formal common opportunities for the R203 kit."""

from hero_audit_hammer_dragon_choices import HammerDragonChoices, Position, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.hammer_dragon import StationarySmashTrait
from wujiang.tactical.rooms import ai


class HammerDragonCommon(HammerDragonChoices):
    @staticmethod
    def strike(owner, target):
        return dict(type='attack', unit_id=owner.unit_id, target_unit_id=target.unit_id)

    @staticmethod
    def protection(owner):
        return dict(type='chain_react', unit_id=owner.unit_id, action_code='protection',
                    target_unit_ids=[owner.unit_id])

    def standard_drain_funds_the_only_real_lethal_attack_protection(self):
        owner = create_hero('excel_r203', 1)
        funded, empty, distant = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(owner, 5, 5), (funded, 6, 5), (empty, 5, 4), (distant, 7, 5)],
                           (owner, funded, empty, distant))
        owner.current_hp, owner.current_mana, owner.cannot_move = 0.25, 0, True
        for foe in (funded, empty, distant):
            foe.current_hp = foe.max_health = 6
            foe.base_stats.defense = 8
        funded.current_mana, empty.current_mana, distant.current_mana = 2, 0, 3
        funded.base_stats.attack = 8
        self.play(board, self.skill(owner, 'hammer_dragon_roar'))
        for _ in range(2):
            self.play(board, self.skill(owner, 'drsmash'))
            self.play(board, self.square(owner, 6, 5))
        smash = owner.get_skill('drsmash')
        self.assertEqual((smash.mana_cost_for_payload(board, owner), owner.attacks_used), (1.5, 2))
        self.assertEqual((owner.current_mana, funded.current_mana), (0, 2))
        self.assertFalse(smash.can_use(board, owner)[0])

        code = 'drain_mana'
        hand = self.skill(owner, code, target_unit_id=funded.unit_id)
        outside = self.skill(owner, code, target_unit_id=distant.unit_id)
        with self.assertRaises(core.ActionError):
            board.perform_action(outside)
        self.save_board(board, owner, '范围1可吸邻身敌人的一魔，距离2敌人不可选，真实吸到的一魔可挡下一次致命普攻。')

        control = self.restore()
        self.advance(control, control.get_unit(funded.unit_id))
        self.play(control, self.strike(funded, owner))
        self.assertNotIn(owner.unit_id, control.units)

        def finish(world, command):
            source, threat = world.get_unit(owner.unit_id), world.get_unit(funded.unit_id)
            self.assertEqual((command.get('type'), command.get('skill_code'), command.get('target_unit_id')),
                             ('skill', code, threat.unit_id))
            self.play(world, command)
            self.assertEqual((source.current_mana, threat.current_mana, source.get_skill(code).uses_this_turn),
                             (1, 1, 1))
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            self.assertEqual((source.current_mana, threat.current_mana, source.get_skill(code).uses_this_turn), (1, 1, 1))
            self.advance(world, threat)
            world.perform_action(self.strike(threat, source))
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, self.protection(source))
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 1))
            return dict(actual_mana_transfer=1, survived=True, protection_paid=1)

        expected = finish(board, hand)
        trial = self.restore()
        chosen = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, skip_defeat=True, standard=chosen)
        actual = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, skip_defeat=True, standard=chosen,
                      standard_result=actual)

    def standard_fly_leap_crosses_friendly_blocker_and_disables_stationary_free_smash(self):
        owner, ally, victim, reserve = (create_hero(code, side) for code, side in
                                      (('excel_r203', 1), ('bard', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 5), (ally, 5, 5), (victim, 9, 5), (reserve, 12, 8)],
                           (owner, victim, reserve, ally))
        owner.current_mana, victim.current_mana, reserve.current_mana = 1, 0, 0
        victim.current_hp, victim.base_stats.defense = 0.25, 4
        board.blocked_cells.update((x, y) for x in range(2, 10) for y in (4, 6))
        hand = self.skill(owner, 'fly_leap', x=7, y=5)
        strike = self.square(owner, 8, 5)
        for invalid in (self.move(owner, 7, 5), self.skill(owner, 'fly_leap', x=6, y=5),
                        self.skill(owner, 'fly_leap', x=8, y=5), strike):
            with self.assertRaises(core.ActionError):
                board.perform_action(invalid)
        blocker = create_hero('bard', 1)
        board.add_unit(blocker, Position(7, 5))
        with self.assertRaises(core.ActionError):
            board.perform_action(hand)
        board.remove_unit(blocker)
        self.assertEqual((owner.position, owner.current_mana, owner.get_skill('fly_leap').uses_this_turn),
                         (Position(4, 5), 1, 0))
        self.assertNotIn(victim.unit_id, board.basic_attack_target_ids_for_payload(owner))
        self.save_board(board, owner, '己方挡住窄廊。只有直线三格飞跃能马上接上范1相交的2×2方阵；已移动会失原地免费重锤。')

        def finish(world, action):
            source, friend = world.get_unit(owner.unit_id), world.get_unit(ally.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('unit_id')),
                             ('skill', 'fly_leap', source.unit_id))
            stationary = next(trait for trait in source.traits if isinstance(trait, StationarySmashTrait))
            self.assertTrue(stationary.free_available(world, source))
            self.play(world, action)
            self.assertEqual((source.position, friend.position, source.current_mana,
                              source.get_skill('fly_leap').uses_this_turn), (Position(7, 5), Position(5, 5), 0, 1))
            self.assertTrue(source.moved_this_turn)
            self.assertFalse(stationary.free_available(world, source))
            self.assertEqual(source.get_skill('drsmash').mana_cost_for_payload(world, source), 0)
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(self.skill(source, 'fly_leap', x=4, y=5))
            self.play(world, strike)
            self.assertNotIn(victim.unit_id, world.units)
            return dict(landed=source.position.to_dict(), defeated=victim.unit_id, lost_stationary_free=True,
                        kept_periodic_free=True)

        expected = finish(board, hand)
        trial = self.restore()
        chosen = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, standard=chosen)
        actual = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=chosen, standard_result=actual)

    def standard_protection_saves_lethal_hit_and_renews_for_each_enemy_slot(self):
        owner = create_hero('excel_r203', 1)
        first, second = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (first, 6, 5), (second, 5, 6)], (first, second, owner))
        owner.current_hp, owner.current_mana = 0.25, 2
        first.base_attack_actions_per_turn = 2
        for foe in (first, second):
            foe.current_mana, foe.base_stats.attack = 0, 8
            foe.current_hp = foe.max_health = 5
        incoming = self.strike(first, owner)
        board.perform_action(incoming)
        self.assertEqual(board.pending_chain.current_unit_id(), owner.unit_id)
        self.assertEqual(owner.get_skill('protection').chain_speed, 2)
        self.save_board(board, owner, '真致命连锁，有两魔可用。同一敌轮只能保护一次，另一敌轮重新合法。')

        doomed = self.restore()
        self.settle(doomed)
        self.assertNotIn(owner.unit_id, doomed.units)

        def finish(world, command):
            source, attacker, next_attacker = (world.get_unit(unit.unit_id) for unit in (owner, first, second))
            protection = source.get_skill('protection')
            self.assertEqual((command.get('action_code'), command.get('unit_id')), ('protection', source.unit_id))
            self.play(world, command)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields(),
                              protection.uses_this_turn), (0.25, 1, 1, 1))
            world.perform_action(self.strike(attacker, source))
            actions = world.reaction_snapshot_for(source)['actions'] if world.pending_chain else []
            self.assertNotIn('protection', {item['action_code'] for item in actions})
            self.settle(world)
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 1, 0))
            self.advance(world, next_attacker)
            world.perform_action(self.strike(next_attacker, source))
            self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
            self.play(world, self.protection(source))
            self.assertEqual((source.current_hp, source.current_mana, source.total_shields()), (0.25, 0, 1))
            self.advance(world, source)
            self.assertEqual(source.total_shields(), 0)
            return dict(first_attack_survived=True, second_absorbed_by_remaining_shield=True,
                        second_enemy_turn_reused=True, shield_expired=True)

        hand = self.protection(owner)
        expected = finish(board, hand)
        trial = self.restore()
        controlled = trial.get_unit(owner.unit_id)
        chosen = ai.choose_chain_reaction(trial, controlled, trial.reaction_snapshot_for(controlled)['actions'], 'standard')
        self.evidence(manual=hand, manual_result=expected, skip_defeat=True, standard=chosen)
        self.assertIsNotNone(chosen)
        actual = finish(trial, chosen)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, skip_defeat=True, standard=chosen,
                      standard_result=actual)
