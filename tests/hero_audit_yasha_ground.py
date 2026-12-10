"""R213 unrestricted rider-and-ship Standard choice for native grounded cannon."""

from hero_audit_yasha_native_choices import YashaNativeChoices, Position, create_hero


class YashaGroundChoices(YashaNativeChoices):
    def standard_ground_cannon_chooses_real_double_kill_over_immune_rush_foil(self):
        rider, ally = [create_hero(code, 1) for code in ('excel_r213', 'bard')]
        first, second, decoy, melee, reserve = [create_hero('bard', 2) for _ in range(5)]
        board, ship = self.yasha_board([(rider, 4, 4), (ally, 9, 4), (first, 8, 4), (second, 9, 5),
                                        (decoy, 1, 4), (melee, 3, 3), (reserve, 14, 10)],
                                       (rider, first, second, decoy, melee, reserve, ally))
        for target in (first, second):
            target.current_hp, target.current_mana, target.base_stats.defense = 0.5, 0, 5
        melee.current_hp, melee.current_mana, melee.base_stats.defense = 0.5, 0, 4
        melee.magic_immunity = True
        decoy.current_hp, decoy.current_mana, decoy.physical_immunity = 1, 0, True
        ally.current_hp, ally.current_mana = 0.5, 0
        self.assertFalse(board.unit_in_weather('大海', ship))
        self.assertEqual((ship.stat('attack'), ship.stat('speed'), len(board.all_units())), (5, 3, 30))
        self.assertIn(melee.unit_id, board.basic_attack_target_ids_for_payload(rider))
        shot = self.cannon(ship, 8, 4)
        rush = self.rush(ship, 1, 4)
        real_receivers = {first.unit_id, second.unit_id}
        self.assertEqual(self.cannon_targets(board, shot), real_receivers)
        self.assertEqual(ship.get_skill('yasha_ship_rush').route(board, ship, Position(1, 4))[-1], Position(2, 4))
        self.assertTrue(ship.get_skill('yasha_ship_rush').can_use(board, ship, rush)[0])
        self.save_board(board, ship, '陆上30单位。船的2×2炮击可击杀东边两敌且保区内友方；夜叉可先普攻击杀西北邻敌；西驶物免诱饵没有伤害且会离开双杀角格。')

        rider_trial = self.restore()
        rider_melee = self.strike(rider, melee)
        self.play(rider_trial, rider_melee)
        self.assertNotIn(melee.unit_id, rider_trial.units)
        self.assertTrue(real_receivers <= rider_trial.units.keys())
        self.assertEqual(rider_trial.get_unit(ship.unit_id).attacks_used, 0)

        rush_trial = self.restore()
        boat = rush_trial.get_unit(ship.unit_id)
        self.play(rush_trial, rush)
        self.assertEqual(rush_trial.get_unit(rider.unit_id).position, Position(2, 4))
        self.assertIs(rush_trial.mounted_unit_for(rush_trial.get_unit(rider.unit_id)), boat)
        self.assertFalse(real_receivers <= self.cannon_targets(rush_trial, shot))
        immune_shot = self.cannon(boat, 0, 4)
        self.assertEqual(self.cannon_targets(rush_trial, immune_shot), {decoy.unit_id})
        self.play(rush_trial, immune_shot)
        self.assertEqual(rush_trial.get_unit(decoy.unit_id).current_hp, 1)
        self.assertTrue(real_receivers <= rush_trial.units.keys())

        def finish(world, action):
            source = world.get_unit(rider.unit_id)
            boat = world.get_unit(ship.unit_id)
            declared = world.build_queued_action(action)
            self.play(world, action)
            return dict(actor=declared.actor_id, receiver_ids=sorted(declared.target_unit_ids),
                        area_cells=[cell.to_dict() for cell in sorted(declared.target_cells, key=lambda cell: (cell.y, cell.x))],
                        half_pierce=bool(declared.payload.get('half_ignore_shield')),
                        unique_receivers=len(set(declared.target_unit_ids)) == len(declared.target_unit_ids),
                        actual_kills=sorted(real_receivers - world.units.keys()), friendly_hp=world.get_unit(ally.unit_id).current_hp,
                        decoy_hp=world.get_unit(decoy.unit_id).current_hp, melee_alive=melee.unit_id in world.units,
                        ship_attack_spent=boat.attacks_used, rider_attack_spent=source.attacks_used,
                        mounted=world.mounted_unit_for(source) is boat)

        expected = finish(board, shot)
        self.assertEqual(expected, dict(actor=ship.unit_id, receiver_ids=sorted(real_receivers),
                                        area_cells=[dict(x=x, y=y) for y in (4, 5) for x in (8, 9)],
                                        half_pierce=False, unique_receivers=True, actual_kills=sorted(real_receivers),
                                        friendly_hp=0.5, decoy_hp=1, melee_alive=True,
                                        ship_attack_spent=1, rider_attack_spent=0, mounted=True))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(ship.unit_id))
        self.evidence(manual=shot, manual_result=expected, standard=choice, ship_candidates=rows,
                      rider_single_kill_foil=rider_melee, immune_rush_foil=rush, immune_shot=immune_shot,
                      actual_units=30)
        actual = finish(trial, choice)
        self.evidence(manual=shot, manual_result=expected, standard=choice, standard_result=actual, ship_candidates=rows,
                      rider_single_kill_foil=rider_melee, immune_rush_foil=rush, immune_shot=immune_shot,
                      actual_units=30)
        self.assertEqual(actual, expected)
