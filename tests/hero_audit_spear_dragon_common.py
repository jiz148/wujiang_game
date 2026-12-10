"""R204 common actives on three signed standard/manual boards."""

from hero_audit_spear_dragon_choices import Position, SpearDragonChoices, create_hero
from wujiang.tactical.engine import core


class SpearDragonCommon(SpearDragonChoices):
    def native_chain_hits_the_first_unit_and_does_not_move_through_a_blocked_landing(self):
        owner, near, far = (create_hero(key, side) for key, side in
                            (('excel_r204', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 4), (near, 7, 4), (far, 9, 4)], (owner, near, far))
        owner.current_mana, near.current_mana, far.current_mana = 1, 0, 0
        near.shields = 1
        line = self.skill(owner, 'chain_pull', cells=[dict(x=x, y=4) for x in range(5, 10)])
        self.assertEqual(board.build_queued_action(line).target_unit_ids, [near.unit_id])
        self.play(board, line)
        self.assertEqual((near.position, far.position, near.shields, owner.current_mana),
                         (Position(7, 4), Position(9, 4), 0, 0.5))
        self.advance(board, owner)
        board.blocked_cells.add((5, 4))
        owner.current_mana = 0.5
        self.play(board, line)
        self.assertEqual((near.position, far.position, owner.current_mana, owner.get_skill('chain_pull').uses_this_turn),
                         (Position(7, 4), Position(9, 4), 0, 1))
        self.assertTrue(any('没有合法落点' in message for message in board.logs))

    def compare_active(self, board, hand, settle, **context):
        expected = settle(board, hand)
        trial = self.restore()
        selected = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, standard=selected, **context)
        actual = settle(trial, selected)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, standard=selected, standard_result=actual, **context)

    def standard_chain_pulls_a_fifth_cell_enemy_into_a_real_kill(self):
        owner, target, reserve = (create_hero(code, side) for code, side in
                                  (('excel_r204', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 5, 5), (target, 10, 5), (reserve, 12, 8)], (owner, target, reserve))
        owner.current_mana, owner.cannot_move = 0.5, True
        target.current_hp, target.current_mana, target.base_stats.defense = 0.25, 0, 4
        reserve.current_mana = 0
        self.play(board, self.skill(owner, 'spear_dragon_rage'))
        self.assertNotIn(target.unit_id, board.basic_attack_target_ids_for_payload(owner))
        self.assertFalse(owner.get_skill('drdush').can_use(board, owner)[0])
        hand = self.skill(owner, 'chain_pull', cells=[dict(x=x, y=5) for x in range(6, 11)])
        self.save_board(board, owner, '矛星不能移动，五格远的残血敌仅可用半魔链条拉近再普攻击破。')

        def finish(world, choice):
            source, foe = world.get_unit(owner.unit_id), world.get_unit(target.unit_id)
            self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('unit_id')),
                             ('skill', 'chain_pull', source.unit_id))
            self.play(world, choice)
            skill = source.get_skill('chain_pull')
            self.assertEqual((source.position, foe.position, source.current_mana, skill.uses_this_turn),
                             (Position(5, 5), Position(6, 5), 0, 1))
            source.gain_mana(0.5)
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            self.assertEqual((source.current_mana, skill.uses_this_turn, foe.position), (0.5, 1, Position(6, 5)))
            self.play(world, self.strike(source, foe))
            self.assertNotIn(target.unit_id, world.units)
            return dict(actual_mana_fee=0.5, pull_distance=4, defeated=target.unit_id)

        self.compare_active(board, hand, finish)

    def standard_shensu_uses_the_only_reliable_initial_six_step_kill_window(self):
        owner, target, reserve = (create_hero(code, side) for code, side in
                                  (('excel_r204', 1), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 5), (target, 11, 5), (reserve, 14, 7)], (owner, target, reserve))
        owner.current_mana = 1
        target.current_hp, target.current_mana, target.base_stats.defense = 0.25, 0, 4
        reserve.current_mana = 0
        self.play(board, self.skill(owner, 'spear_dragon_rage'))
        for _ in range(5):
            self.advance(board, owner)
        owner.current_mana = 1
        target.current_hp = 0.25
        hand, route = self.skill(owner, 'shensu'), self.move(owner, 10, 5)
        self.assertEqual(owner.normal_move_distance(), 3)
        self.assertNotIn(target.unit_id, board.basic_attack_target_ids_for_payload(owner))
        with self.assertRaises(core.ActionError):
            board.perform_action(route)
        self.save_board(board, owner, '原速只能走3，敌军距7。神速后普通移动6格可当轮普攻击破；未掷骰仍有确定路径。')

        def finish(world, choice):
            source, foe = world.get_unit(owner.unit_id), world.get_unit(target.unit_id)
            self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('unit_id')),
                             ('skill', 'shensu', source.unit_id))
            self.play(world, choice)
            self.assertEqual((source.current_mana, source.normal_move_distance()), (0, 6))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            self.assertEqual((source.current_mana, source.get_skill('shensu').uses_this_turn), (1, 1))
            self.play(world, route)
            self.assertEqual((source.position, source.normal_move_distance(), source.has_status('神速')),
                             (Position(10, 5), 3, False))
            self.play(world, self.strike(source, foe))
            self.assertNotIn(target.unit_id, world.units)
            return dict(actual_normal_distance=6, extra_moves_consumed=False, defeated=target.unit_id)

        self.compare_active(board, hand, finish)

    def standard_harden_prevents_three_actual_unchainable_attacks_over_separate_turns(self):
        owner = create_hero('excel_r204', 1)
        threats = [create_hero('excel_r208', 2) for _ in range(3)]
        board = self.board([(owner, 5, 5), (threats[0], 1, 5), (threats[1], 5, 1), (threats[2], 9, 5)],
                           (owner, *threats))
        owner.current_hp, owner.current_mana, owner.cannot_move = 0.625, 1.5, True
        for foe in threats:
            foe.current_mana, foe.base_stats.attack, foe.base_stats.attack_range = 0, 3, 4
            self.assertIn('伪神器不可连锁', {trait.name for trait in foe.traits})
        self.play(board, self.skill(owner, 'spear_dragon_rage'))
        prior = self.skill(owner, 'chain_pull', cells=[dict(x=x, y=x) for x in range(6, 11)])
        self.play(board, prior)
        self.assertEqual(owner.current_mana, 1)
        hand = self.skill(owner, 'harden')
        self.save_board(board, owner, '三次来自不同敌方回合的伪神器不可连锁普攻，不能靠格挡/回避。硬化三次均减伤。')

        def incoming(world):
            source = world.get_unit(owner.unit_id)
            hp = []
            for enemy in threats:
                foe = world.get_unit(enemy.unit_id)
                self.advance(world, foe)
                world.perform_action(self.strike(foe, source))
                self.assertIsNone(world.pending_chain)
                self.settle(world)
                hp.append(source.current_hp)
            return hp

        past = self.restore()
        skipped = incoming(past)
        self.assertEqual(skipped, [0.375, 0.125, 0])
        self.assertNotIn(owner.unit_id, past.units)

        def finish(world, choice):
            source = world.get_unit(owner.unit_id)
            self.assertEqual((choice.get('type'), choice.get('skill_code'), choice.get('unit_id')),
                             ('skill', 'harden', source.unit_id))
            self.play(world, choice)
            self.assertEqual((source.current_mana, source.stat('defense'), source.get_status('变硬').duration), (0, 5, 2))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            self.assertEqual((source.current_mana, source.get_skill('harden').uses_this_turn,
                              source.stat('defense')), (1, 1, 5))
            hp = incoming(world)
            self.assertEqual(hp, [0.5, 0.375, 0.25])
            self.advance(world, source)
            self.assertEqual(source.get_status('变硬').duration, 1)
            self.assertFalse(source.get_skill('harden').can_use(world, source, hand)[0])
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.has_status('变硬')), (4, False))
            self.play(world, hand)
            self.assertEqual((source.current_mana, source.stat('defense')), (0, 5))
            return dict(three_actual_hp=hp, expired_and_recast=True)

        self.compare_active(board, hand, finish, unbuffed_old_hp=skipped)
