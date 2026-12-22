"""R217 native Pierce and Rending against real controls under full Standard."""
from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero


class JoeCommonAudit(LucunChoices):
    def attack_board(self, joe, pieces):
        prep = create_hero('bard', 2)
        units = [(joe, 8, 8), (prep, 3, 7), *pieces]
        board = self.board(units, tuple(unit for unit, _, _ in units))
        self.assertEqual(len(board.all_units()), 30)
        joe.current_mana = 4
        for unit, _, _ in units[1:]:
            unit.current_hp = unit.max_health = 8
            unit.current_mana = 0
            unit.base_stats.defense = 3
        prep.shields = 1
        remote = [Position(x, y).to_dict() for y in range(2, 9) for x in range(7)]
        fan = self.skill(joe, 'joe_feather_fan', cells=remote)
        queued = board.build_queued_action(fan)
        self.assertEqual(queued.target_unit_ids, [prep.unit_id])
        self.play(board, fan)
        self.assertEqual((prep.current_hp, prep.total_shields(), joe.current_mana,
                          joe.get_skill('joe_feather_fan').uses_this_turn), (8, 0, 4, 1))
        self.assertFalse(joe.get_skill('joe_feather_fan').can_use(board, joe, fan)[0])
        self.assertEqual(joe.attacks_used, 0)
        return board

    def pierce(self, joe, *coords):
        return self.skill(joe, 'pierce', cells=[dict(x=x, y=y) for x, y in coords])

    def standard_native_paid_pierce_takes_two_kills_and_reopens_after_own_turn(self):
        joe = create_hero('excel_r217', 1)
        near, far, south, west = [create_hero('bard', 2) for _ in range(4)]
        board = self.attack_board(joe, [(near, 9, 8), (far, 10, 8), (south, 8, 10), (west, 6, 10)])
        for unit in (near, far, south, west):
            unit.physical_immunity = True
        for unit in (near, far, south):
            unit.current_hp = 0.5
        double = self.pierce(joe, (9, 8), (10, 8))
        single = self.pierce(joe, (8, 9), (8, 10))
        last = self.pierce(joe, (7, 9), (6, 10))
        self.assertCountEqual(board.build_queued_action(double).target_unit_ids, [near.unit_id, far.unit_id])
        self.assertEqual(board.build_queued_action(single).target_unit_ids, [south.unit_id])
        self.assertEqual(board.build_queued_action(last).target_unit_ids, [west.unit_id])
        self.save_board(board, joe, '羽毛扇已在独立西区破盾，未造成伤害。东线能双杀物免，南线合法仅一杀，普通攻击对近敌无伤。')

        basic = self.restore()
        self.play(basic, self.strike(joe, near))
        self.assertEqual(basic.get_unit(near.unit_id).current_hp, 0.5)
        single_branch = self.restore()
        self.play(single_branch, single)
        self.assertNotIn(south.unit_id, single_branch.units)
        self.assertTrue(all(unit.unit_id in single_branch.units for unit in (near, far)))

        def settle(world, action):
            source, shieldless = (world.get_unit(unit.unit_id) for unit in (joe, west))
            self.assertEqual(action.get('skill_code'), 'pierce')
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [near.unit_id, far.unit_id])
            skill = source.get_skill('pierce')
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (near, far)))
            self.assertEqual((source.current_mana, source.attacks_used, skill.uses_this_turn), (2.5, 0, 1))
            self.assertEqual(world.get_unit(south.unit_id).current_hp, 0.5)
            self.play(world, single)
            self.assertNotIn(south.unit_id, world.units)
            self.assertEqual((source.current_mana, skill.uses_this_turn), (1, 2))
            source.gain_mana(1)  # Fixture restores enough to prove the rejection is the usage cap.
            self.assertTrue(source.can_pay_mana(1.5))
            with self.assertRaises(core.ActionError) as refused:
                world.perform_action(last)
            self.assertIn('次数', str(refused.exception))
            self.assertEqual((source.current_mana, skill.uses_this_turn, shieldless.current_hp), (2, 2, 8))
            self.advance(world, source)
            before = shieldless.current_hp
            self.play(world, last)
            self.assertEqual((source.current_mana, skill.uses_this_turn, before - shieldless.current_hp), (0.5, 1, 0.5))
            return dict(east_kills=2, ordinary_used=source.attacks_used, initial_paid=1.5,
                        second_paid=1.5, third_rejected_with_mana=True, next_own_hit=0.5,
                        native_fan_was_actually_spent=True)

        self.compare_active(board, joe, double, settle, alternative_real_kills=1,
                            ordinary_attack_stopped_by_physical_immunity=True)

    def standard_native_rending_defeats_one_shielded_unit_where_two_other_actions_do_not(self):
        joe = create_hero('excel_r217', 1)
        shielded, immune, following = [create_hero('bard', 2) for _ in range(3)]
        board = self.attack_board(joe, [(shielded, 9, 8), (immune, 10, 8), (following, 8, 10)])
        shielded.current_hp, shielded.shields = 0.5, 1
        immune.magic_immunity = True
        immune.physical_immunity = True
        following.magic_immunity = following.physical_immunity = True
        rending = self.skill(joe, 'rending', **shielded.position.to_dict())
        ordinary = self.strike(joe, shielded)
        paid = self.pierce(joe, (9, 8), (10, 8))
        skill = joe.get_skill('rending')
        self.assertTrue(skill.is_ultimate)
        self.assertEqual((skill.max_uses_per_battle, skill.mana_cost_for_payload(board, joe, rending)), (1, 0))
        queued = board.build_queued_action(rending)
        self.assertEqual((queued.target_cells, queued.target_unit_ids), ([Position(9, 8)], [shielded.unit_id]))
        self.assertTrue(queued.payload['ignore_shield'])
        self.save_board(board, joe, '实际羽毛扇已在独立西区结算。合法普通攻击和付费穿刺只能打一层盾；零魔撕裂只打该选定格，能够破盾击破。')

        controls = []
        for label, command in (('ordinary', ordinary), ('paid_pierce', paid)):
            world = self.restore()
            self.play(world, command)
            source, target, other = (world.get_unit(unit.unit_id) for unit in (joe, shielded, immune))
            row = dict(command=label, remaining_target_hp=target.current_hp,
                       target_shields=target.total_shields(), other_hp=other.current_hp, mana=source.current_mana)
            controls.append(row)
            self.assertEqual((target.current_hp, target.total_shields(), other.current_hp), (0.5, 0, 8))
            self.assertEqual(source.current_mana, 4 if label == 'ordinary' else 2.5)

        def settle(world, action):
            source = world.get_unit(joe.unit_id)
            self.assertEqual((action.get('type'), action.get('skill_code')), ('skill', 'rending'))
            declaration = world.build_queued_action(action)
            self.assertEqual(declaration.target_cells, [Position(9, 8)])
            self.play(world, action)
            self.assertNotIn(shielded.unit_id, world.units)
            self.assertEqual(world.get_unit(immune.unit_id).current_hp, 8)
            self.assertEqual((source.current_mana, source.attacks_used, source.get_skill('rending').uses_this_battle),
                             (4, 0, 1))
            self.advance(world, source)
            later = world.get_unit(following.unit_id)
            second = self.skill(source, 'rending', **later.position.to_dict())
            self.assertTrue(world.unit_target_in_range_and_line(source, later, source.targeting_range()))
            with self.assertRaises(core.ActionError) as refused:
                world.perform_action(second)
            self.assertIn('本场', str(refused.exception))
            self.assertEqual((source.current_mana, later.current_hp), (4, 8))
            return dict(killed=True, hit_cells=[Position(9, 8).to_dict()], paid=0, renewed_turn_refused=True)

        self.compare_active(board, joe, rending, settle, controls=controls)
