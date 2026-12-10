"""R214 Rose and Thorn useful control decisions on signed thirty-unit boards."""

import random

from hero_audit_lucun_wall_choices import LucunChoices, core, create_hero


class YuanosukeControlChoices(LucunChoices):
    def standard_rose_hits_four_corners_and_its_real_public_seal_stops_heal_once(self):
        owner = create_hero('excel_r214', 1)
        healer, *others = [create_hero('bard', 2) for _ in range(4)]
        reserve = create_hero('bard', 2)
        board = self.board([(owner, 5, 5), (healer, 4, 4), (others[0], 4, 6), (others[1], 6, 4),
                            (others[2], 6, 6), (reserve, 14, 9)], (owner, healer, *others, reserve))
        targets = {unit.unit_id for unit in (healer, *others)}
        for enemy in (healer, *others):
            enemy.current_hp, enemy.max_health, enemy.base_stats.defense = 2, 4, 3
            enemy.physical_immunity = enemy.magic_immunity = True
            enemy.current_mana = 0
        healer.current_mana = 2
        hand = self.skill(owner, 'rose_cut', payment_code='paid')
        self.assertEqual(board.build_queued_action(hand).target_unit_ids[0], healer.unit_id)
        self.assertEqual(set(board.build_queued_action(hand).target_unit_ids), targets)
        self.save_board(board, owner, '四角物免魔免敌均在玫瑰覆盖内，其他形状不能一并控制。固定公开骰分支验证玫瑰实际封住敌方回血。标准选招前不会知道实骰。')
        seed = 7

        def finish(world, action):
            self.assertEqual(action.get('skill_code'), 'rose_cut')
            declared = world.build_queued_action(action)
            self.assertEqual(set(declared.target_unit_ids), targets)
            previous = random.getstate()
            try:
                random.seed(seed)
                before_roll = random.getstate()
                self.play(world, action)
                self.assertNotEqual(random.getstate(), before_roll)
            finally:
                random.setstate(previous)
            hp_after = 1 if action.get('payment_code') == 'paid' else 1.5
            self.assertEqual([world.get_unit(unit_id).current_hp for unit_id in targets], [hp_after] * 4)
            target = world.get_unit(healer.unit_id)
            self.assertEqual(target.get_status('玫瑰封技').skill_code, 'heal')
            self.assertTrue(any('回血' in line and '玫瑰暂时封住' in line for line in world.logs))
            self.advance(world, target)
            heal = self.skill(target, 'heal', target_unit_id=target.unit_id)
            before = target.current_hp, target.current_mana
            with self.assertRaises(core.ActionError):
                world.perform_action(heal)
            self.assertEqual((target.current_hp, target.current_mana), before)
            self.advance(world, target)
            self.assertIsNone(target.get_status('玫瑰封技'))
            hp = target.current_hp
            self.play(world, heal)
            self.assertEqual(target.current_hp, hp + 0.25)
            return dict(real_hit_count=4, hit_damage=2 - hp_after, real_named_seal='heal', next_turn_heal_denied=True,
                        following_turn_heal_restored=True, real_hp_recovered=0.25, public_seed=seed)

        free_result = finish(self.restore(), {**hand, 'payment_code': 'free'})
        self.compare_active(board, owner, hand, finish, free_wounds_and_still_seals=free_result)

    def standard_thorn_stops_real_healing_and_stationary_mana_for_two_in_a_line(self):
        owner = create_hero('excel_r214', 1)
        healer, far, reserve = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(owner, 5, 5), (healer, 7, 5), (far, 9, 5), (reserve, 14, 9)],
                           (owner, healer, far, reserve))
        for enemy in (healer, far):
            enemy.current_hp, enemy.max_health, enemy.base_stats.defense = 2, 4, 3
            enemy.magic_immunity = enemy.physical_immunity = True
        healer.current_mana, far.current_mana = 2, 0
        hand = self.skill(owner, 'thorn_cut', cells=[dict(x=x, y=5) for x in (6, 7, 8, 9)], payment_code='paid')
        self.assertCountEqual(board.build_queued_action(hand).target_unit_ids, [healer.unit_id, far.unit_id])
        self.save_board(board, owner, '两名魔免吟游诗人相隔两格，蔷薇能一条线同时伤两者，并真实阻止前敌下轮的自疗与原地回魔。')

        def recover(world):
            target = world.get_unit(healer.unit_id)
            self.advance(world, target)
            hp, mana = target.current_hp, target.current_mana
            self.play(world, self.skill(target, 'heal', target_unit_id=target.unit_id))
            healed = target.current_hp - hp
            fee = mana - target.current_mana
            before_end = target.current_mana
            self.play(world, dict(type='end_turn'))
            return dict(active_recovery=healed, mana_spent=fee, stationary_mana=target.current_mana - before_end,
                        stationary_health=target.current_hp - hp - healed, expired=not target.has_status('蔷薇禁回'))

        alternate = recover(self.restore())
        self.assertEqual(alternate, dict(active_recovery=0.25, mana_spent=1, stationary_mana=1,
                                         stationary_health=0.25, expired=True))
        wind = self.restore()
        self.play(wind, self.skill(owner, 'wind_demon_cut', x=9, y=4, choice_code='down_right',
                                   payment_code='paid'))
        self.assertEqual(wind.get_unit(far.unit_id).current_hp, 2)

        def finish(world, action):
            self.assertEqual(action.get('skill_code'), 'thorn_cut')
            self.play(world, action)
            self.assertEqual([world.get_unit(unit.unit_id).current_hp for unit in (healer, far)], [1, 1])
            self.assertTrue(all(world.get_unit(unit.unit_id).has_status('蔷薇禁回') for unit in (healer, far)))
            actual = recover(world)
            self.assertEqual(actual, dict(active_recovery=0, mana_spent=1, stationary_mana=0,
                                          stationary_health=0, expired=True))
            return actual

        self.compare_active(board, owner, hand, finish, actual_unaffected_heal_and_mana=alternate)
