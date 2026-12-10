"""R213 paid Fly Leap opens an actual lethal normal attack after its ship falls."""

from hero_audit_yasha_native_choices import YashaNativeChoices, Position, core, create_hero


class YashaLeapChoices(YashaNativeChoices):
    @staticmethod
    def movement(actor, cell):
        return dict(type='move', unit_id=actor.unit_id, **cell.to_dict())

    def leap(self, actor, cell):
        return self.skill(actor, 'fly_leap', **cell.to_dict())

    def standard_unmounted_fly_leap_crosses_uncrossable_ground_for_real_ordinary_kill(self):
        rider = create_hero('excel_r213', 1)
        shooter, victim, reserve = [create_hero(code, 2) for code in ('bard', 'elite_soldier', 'bard')]
        board, ship = self.yasha_board([(rider, 5, 5), (shooter, 1, 5), (victim, 9, 5), (reserve, 14, 10)],
                                       (rider, shooter, victim, reserve), total=31)
        board.special_terrain_cells.update((7, y) for y in range(board.height))
        ship.current_hp = 0.5
        shooter.current_mana, shooter.base_stats.attack = 0, 8
        shooter.physical_immunity = shooter.magic_immunity = True
        victim.current_hp, victim.current_mana, victim.base_stats.defense, victim.magic_immunity = 0.5, 0, 4, True
        self.advance(board, shooter)
        rider_hp = rider.current_hp
        self.play(board, self.strike(shooter, rider))
        self.assertNotIn(ship.unit_id, board.units)
        self.assertIsNone(board.mounted_unit_for(rider))
        self.assertEqual(rider.current_hp, rider_hp)
        self.advance(board, rider)
        rebuild = rider.get_skill('yasha_four_leg_ship')
        self.assertFalse(rebuild.can_use(board, rider)[0])
        self.assertTrue(rider.has_status('四脚巨船重召冷却'))
        self.assertEqual((len(board.all_units()), rider.position, rider.current_mana), (30, Position(5, 5), 4))
        self.assertNotIn(victim.unit_id, board.basic_attack_target_ids_for_payload(rider))
        target = Position(8, 5)
        hand = self.leap(rider, target)
        self.save_board(board, rider, '船被敌人以正式普攻击毁，夜叉的隔轮重召冷却仍然生效。整列地形挡住步行，付费飞跃三格能立刻普攻击杀唯一够近的魔免敌。')

        grounded = self.restore()
        with self.assertRaises(core.ActionError):
            grounded.perform_action(self.movement(rider, target))
        with self.assertRaises(core.ActionError):
            grounded.perform_action(self.strike(rider, victim))
        with self.assertRaises(core.ActionError):
            grounded.perform_action(self.leap(rider, Position(7, 5)))
        self.assertEqual((grounded.get_unit(rider.unit_id).current_mana, grounded.get_unit(victim.unit_id).current_hp),
                         (4, 0.5))

        def finish(world, first):
            actor = world.get_unit(rider.unit_id)
            self.play(world, first)
            followup = None
            if world.unit_belongs_to_current_turn(actor) and victim.unit_id in world.basic_attack_target_ids_for_payload(actor):
                followup = self.strike(actor, victim)
                self.play(world, followup)
            return dict(landing=actor.position.to_dict(), paid=4 - actor.current_mana,
                        ordinary_moves_used=actor.normal_move_actions_used, attacks_used=actor.attacks_used,
                        victim_killed=victim.unit_id not in world.units, followup=followup,
                        mounted=world.mounted_unit_for(actor) is not None)

        expected = finish(board, hand)
        self.assertEqual(expected, dict(landing=target.to_dict(), paid=1, ordinary_moves_used=0, attacks_used=1,
                                        victim_killed=True, followup=self.strike(rider, victim), mounted=False))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(rider.unit_id))
        self.evidence(manual=hand, manual_result=expected, actual_walking_refused=True, standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, actual_walking_refused=True, standard=choice,
                      standard_result=actual, candidates=rows)
        self.assertEqual(choice.get('skill_code'), 'fly_leap')
        self.assertEqual(actual, expected)
        winner = trial.get_unit(rider.unit_id)
        next_cell = Position(11, 5)
        next_leap = self.leap(winner, next_cell)
        with self.assertRaises(core.ActionError):
            trial.perform_action(next_leap)
        self.assertEqual((winner.position, winner.current_mana), (target, 3))
        self.advance(trial, winner)
        self.play(trial, next_leap)
        self.assertEqual((winner.position, winner.current_mana), (next_cell, 2))
        self.evidence(manual=hand, manual_result=expected, actual_walking_refused=True, standard=choice,
                      standard_result=actual, candidates=rows, same_personal_turn_rejected=True,
                      next_personal_turn_landed=next_cell.to_dict())

    def standard_mounted_leap_dismounts_when_only_rider_can_win_this_turn(self):
        rider = create_hero('excel_r213', 1)
        opener, final_enemy = [create_hero('bard', 2) for _ in range(2)]
        board, ship = self.yasha_board([(rider, 5, 1), (opener, 4, 1), (final_enemy, 9, 6)],
                                       (rider, opener, final_enemy), total=31)
        board.special_terrain_cells.update((7, y) for y in range(board.height))
        board.blocked_cells.add((5, 8))
        opener.current_hp, opener.current_mana, opener.base_stats.defense = 0.5, 0, 5
        final_enemy.current_hp, final_enemy.current_mana = 0.5, 0
        final_enemy.base_stats.defense, final_enemy.base_stats.attack = 4, 8
        final_enemy.magic_immunity = True
        rider.current_hp, ship.current_hp = 0.25, 0.5
        self.play(board, self.cannon(ship, 3, 1))
        self.assertNotIn(opener.unit_id, board.units)
        self.play(board, self.movement(ship, Position(5, 3)))
        self.play(board, self.rush(ship, 5, 8))
        self.assertIs(board.mounted_unit_for(rider), ship)
        self.assertEqual((rider.position, ship.position), (Position(5, 6), Position(5, 6)))
        self.assertEqual((ship.normal_move_actions_used, ship.attacks_used,
                          ship.get_skill('yasha_ship_rush').uses_this_turn), (1, 1, 1))
        self.assertEqual((len(board.all_units()), rider.normal_move_actions_used, rider.current_mana), (30, 0, 4))
        self.assertEqual([enemy.unit_id for enemy in board.enemy_units(1)], [final_enemy.unit_id])
        landing = Position(8, 6)
        hand = self.leap(rider, landing)
        self.save_board(board, rider, '船的移动、炮击、突进均已实际使用。余一名敌人，夜叉须主动飞跃离船过地形并普攻击杀才能本轮取胜；留船则敌人下一击能打沉巨船。')

        delay = self.restore()
        with self.assertRaises(core.ActionError):
            delay.perform_action(self.movement(rider, landing))
        with self.assertRaises(core.ActionError):
            delay.perform_action(self.strike(rider, final_enemy))
        self.play(delay, dict(type='end_turn'))
        self.assertEqual(delay.current_turn_unit().unit_id, final_enemy.unit_id)
        self.play(delay, self.strike(final_enemy, rider))
        self.assertNotIn(ship.unit_id, delay.units)
        self.assertEqual(delay.get_unit(rider.unit_id).current_hp, 0.25)
        self.assertIsNone(delay.winner)

        def finish(world, action):
            actor = world.get_unit(rider.unit_id)
            self.play(world, action)
            ordinary = None
            if world.unit_belongs_to_current_turn(actor) and final_enemy.unit_id in world.basic_attack_target_ids_for_payload(actor):
                ordinary = self.strike(actor, final_enemy)
                self.play(world, ordinary)
            return dict(winner=world.winner, owner_landing=actor.position.to_dict(), paid=4 - actor.current_mana,
                        rider_still_mounted=world.mounted_unit_for(actor) is not None, ship_still_alive=ship.unit_id in world.units,
                        last_enemy_alive=final_enemy.unit_id in world.units, ordinary_followup=ordinary)

        expected = finish(board, hand)
        self.assertEqual(expected, dict(winner=1, owner_landing=landing.to_dict(), paid=1,
                                        rider_still_mounted=False, ship_still_alive=True, last_enemy_alive=False,
                                        ordinary_followup=self.strike(rider, final_enemy)))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(rider.unit_id))
        self.evidence(manual=hand, manual_result=expected, actual_wait_loses_mount=True,
                      standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, actual_wait_loses_mount=True,
                      standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(choice.get('skill_code'), 'fly_leap')
        self.assertEqual(actual, expected)

        def durable_world():
            world = self.restore()
            world.get_unit(final_enemy.unit_id).current_hp = 2
            world.get_unit(ship.unit_id).current_hp = 2
            return world

        foil = durable_world()
        reckless = finish(foil, hand)
        self.assertTrue(reckless['last_enemy_alive'])
        self.play(foil, dict(type='end_turn'))
        self.play(foil, self.strike(final_enemy, rider))
        self.assertNotIn(rider.unit_id, foil.units)
        careful = durable_world()
        hold, _ = self.standard(careful, careful.get_unit(rider.unit_id))
        self.assertEqual(hold, {'type': 'end_turn'})
        self.play(careful, hold)
        self.play(careful, self.strike(final_enemy, rider))
        careful_rider, careful_ship = (careful.get_unit(unit.unit_id) for unit in (rider, ship))
        self.assertEqual((careful_rider.current_hp, careful_ship.current_hp), (0.25, 1))
        self.assertIs(careful.mounted_unit_for(careful_rider), careful_ship)
        self.evidence(manual=hand, manual_result=expected, actual_wait_loses_mount=True, standard=choice,
                      standard_result=actual, candidates=rows,
                      nonlethal_leap_loses_rider=True, durable_control_standard=hold,
                      durable_control_rider_and_ship_alive=True)
