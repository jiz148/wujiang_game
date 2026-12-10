"""R215 complete Standard decisions for native flight and paid or granted Pierce."""

from types import SimpleNamespace

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class UesugiCommon(LucunChoices):
    def standard_fly_leap_crosses_a_real_ally_and_opens_a_killing_attack(self):
        owner, blocker = [create_hero(code, 1) for code in ('excel_r215', 'bard')]
        victim, reserve = [create_hero('bard', 2) for _ in range(2)]
        board = self.board([(owner, 5, 5), (blocker, 7, 5), (victim, 9, 6), (reserve, 14, 10)],
                           (owner, victim, reserve, blocker))
        board.blocked_cells.update({(7, 3), (7, 4), (7, 6), (7, 7), (9, 5)})
        owner.current_mana = 1
        owner.get_skill('flash_slash').cooldown_remaining = 2
        victim.current_hp, victim.current_mana, victim.base_stats.defense = 0.5, 0, 4
        destination = Position(8, 5)
        hand = self.skill(owner, 'fly_leap', **destination.to_dict())
        attack = self.strike(owner, victim)
        self.assertNotIn(victim.unit_id, board.basic_attack_target_ids_for_payload(owner))
        self.assertEqual(board.find_path(owner, destination, max_distance=3, exact_distance=3,
                                         straight_only=True, ignore_units=True),
                         [Position(x, 5) for x in range(5, 9)])
        self.save_board(board, owner, '一闪冷却、魔只够飞跃。跨过挡在通道的有血盟友，落脚后才能用实际普攻击杀。')
        walk = self.restore()
        denied = dict(type='move', unit_id=owner.unit_id, **destination.to_dict())
        for command in (denied, attack):
            with self.assertRaises(core.ActionError):
                walk.perform_action(command)

        def finish(world, command):
            actor, ally = [world.get_unit(unit.unit_id) for unit in (owner, blocker)]
            before = ally.position, ally.current_hp
            self.assertEqual(command.get('skill_code'), 'fly_leap')
            self.play(world, command)
            self.assertEqual((actor.position, actor.current_mana, actor.normal_move_actions_used),
                             (destination, 0, 0))
            self.play(world, attack)
            self.assertNotIn(victim.unit_id, world.units)
            self.assertEqual((actor.attacks_used, ally.position, ally.current_hp), (1, *before))
            return dict(landing=actor.position.to_dict(), actual_attack=attack, defeated=victim.unit_id,
                        mana_spent=1, ordinary_movement_spent=0)

        self.compare_active(board, owner, hand, finish, actual_walk_and_pre_leap_attack_rejected=True)

    def compare_pierce_modes(self, granted):
        owner = create_hero('excel_r215', 1)
        swords = [create_hero(code, 1) for code in ('excel_r041', 'excel_r047')] if granted else []
        east, far_east, south, reserve = [create_hero('bard', 2) for _ in range(4)]
        allies = [(unit, 11 + index, 9) for index, unit in enumerate(swords)]
        board = self.board([(owner, 5, 5), (east, 6, 5), (far_east, 7, 5), (south, 5, 7),
                            (reserve, 14, 10), *allies], (owner, east, far_east, south, reserve, *swords))
        for unit in (east, far_east, south):
            unit.current_hp, unit.current_mana, unit.base_stats.defense = 0.5, 0, 4
            unit.physical_immunity = True
        owner.get_skill('flash_slash').cooldown_remaining = 2
        owner.current_mana = 0 if granted else 4.5
        grant = 'chess_synergy_pierce'
        self.assertNotIn(grant, owner.skill_map())
        self.assertIsNotNone(owner.get_skill('pierce'))
        if granted:
            team = [owner, *swords]
            catalog = {unit.hero_code: dict(role=unit.role, race=unit.race, attribute=unit.attribute) for unit in team}
            roster = [SimpleNamespace(code=unit.hero_code) for unit in team]
            sword = next(row for row in synergy_counts(roster, catalog) if row['name'] == '剑士')
            self.assertEqual((sword['count'], sword['tier']), (3, 1))
            field = SynergyField({1: [sword]})
            board.add_field_effect(field)
            field.apply_initial(board)
            self.assertIn(grant, owner.skill_map())
            self.assertNotIn(grant, east.skill_map())
        code = grant if granted else 'pierce'
        east_line = self.skill(owner, code, cells=[unit.position.to_dict() for unit in (east, far_east)])
        south_line = self.skill(owner, code, cells=[dict(x=5, y=y) for y in (6, 7)])
        fee = 0 if granted else 1.5
        self.assertEqual(owner.get_skill(code).mana_cost_for_payload(board, owner, east_line), fee)
        self.assertCountEqual(board.build_queued_action(east_line).target_unit_ids, [east.unit_id, far_east.unit_id])
        self.save_board(board, owner, '两个物免目标可被一条穿刺双杀，另一合法同招方向仅能击破一名。')

        ordinary = self.restore()
        self.play(ordinary, self.strike(owner, east))
        self.assertEqual(ordinary.get_unit(east.unit_id).current_hp, 0.5)
        one_kill = self.restore()
        self.play(one_kill, south_line)
        self.assertNotIn(south.unit_id, one_kill.units)
        self.assertIn(east.unit_id, one_kill.units)
        self.assertIn(far_east.unit_id, one_kill.units)

        def finish(world, command):
            actor = world.get_unit(owner.unit_id)
            self.assertEqual(command.get('skill_code'), code)
            self.assertCountEqual(world.build_queued_action(command).target_unit_ids, [east.unit_id, far_east.unit_id])
            mana = actor.current_mana
            self.play(world, command)
            self.assertNotIn(east.unit_id, world.units)
            self.assertNotIn(far_east.unit_id, world.units)
            self.assertEqual((mana - actor.current_mana, actor.attacks_used, actor.get_skill(code).uses_this_turn),
                             (fee, 0, 1))
            self.assertEqual(world.get_unit(south.unit_id).current_hp, 0.5)
            if granted:
                with self.assertRaises(core.ActionError):
                    world.perform_action(south_line)
                self.assertEqual(actor.get_skill('pierce').uses_this_turn, 0)
            else:
                self.play(world, south_line)
                self.assertNotIn(south.unit_id, world.units)
                self.assertEqual((actor.current_mana, actor.get_skill(code).uses_this_turn), (1.5, 2))
                with self.assertRaises(core.ActionError):
                    world.perform_action(south_line)
            return dict(two_east_defeated=True, magic_fee=fee, actual_skill=code,
                        spare_fate_after_second_use='alive' if granted else 'defeated')

        self.compare_active(board, owner, east_line, finish, bad_pierce_actual_kills=1,
                            ordinary_attack_stopped_by_physical_immunity=True)

    def standard_native_paid_pierce_kills_two_physical_immune_targets(self):
        self.compare_pierce_modes(granted=False)

    def standard_granted_sword_pierce_kills_two_at_zero_mana(self):
        self.compare_pierce_modes(granted=True)
