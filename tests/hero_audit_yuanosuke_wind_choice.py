"""R214 Wind Demon chooses certified offense and survival across two legal rays."""

from hero_audit_lucun_wall_choices import LucunChoices, Position, core, create_hero


class YuanosukeWindChoice(LucunChoices):
    def standard_wind_chooses_lethal_safe_ray_over_two_real_shield_blocks(self):
        owner = create_hero('excel_r214', 1)
        east, north, reserve = [create_hero('bard', 2) for _ in range(3)]
        board = self.board([(owner, 5, 5), (east, 10, 5), (north, 5, 0), (reserve, 13, 9)],
                           (owner, east, north, reserve))
        owner.current_hp, owner.current_mana = 0.25, 0
        east.current_hp, east.current_mana, east.base_stats.defense, east.base_stats.attack = 3, 1, 2, 8
        north.current_hp, north.current_mana, north.base_stats.defense, north.magic_immunity = 0.5, 0, 3, True
        hand = self.skill(owner, 'wind_demon_cut', x=5, y=1)
        unsafe = self.skill(owner, 'wind_demon_cut', x=9, y=5)
        wind = owner.get_skill('wind_demon_cut')
        self.assertEqual(wind.routes(board, owner)[Position(5, 1)], [Position(5, y) for y in (4, 3, 2, 1)])
        self.assertEqual(wind.routes(board, owner)[Position(9, 5)], [Position(x, 5) for x in (6, 7, 8, 9)])
        self.assertTrue(wind.can_use(board, owner, hand)[0])
        self.assertTrue(wind.can_use(board, owner, unsafe)[0])
        self.save_board(board, owner, '风魔北进击杀一名魔免敌。东进的两击被吟游诗人一次真实保护挡下，其下一轮能立即击杀只剩1/4血的猿之助。')

        def finish(world, action):
            actor, opponent = (world.get_unit(unit.unit_id) for unit in (owner, east))
            self.assertEqual(action.get('skill_code'), 'wind_demon_cut')
            world.perform_action(action)
            used_protection = False
            for _ in range(8):
                window = world.pending_chain
                if window is None:
                    break
                if window.current_unit_id() == opponent.unit_id and 'protection' in {
                        option.action_code for option in window.options_by_unit.get(opponent.unit_id, [])}:
                    self.assertEqual((window.queued_action.action_type, window.queued_action.payload.get('origin_skill_code')),
                                     ('attack', 'wind_demon_cut'))
                    self.assertEqual(window.queued_action.payload.get('segment_index'), 1)
                    world.perform_action(dict(type='chain_react', unit_id=opponent.unit_id, action_code='protection',
                                              target_unit_ids=[opponent.unit_id]))
                    used_protection = True
                else:
                    world.perform_action(dict(type='chain_skip'))
            self.assertIsNone(world.pending_chain)
            self.settle(world)
            self.assertEqual(opponent.total_shields(), 0)
            self.assertEqual(actor.current_mana, 0)
            location = actor.position
            killed_north = north.unit_id not in world.units
            self.advance(world, opponent)
            return_fire = self.strike(opponent, actor)
            can_retaliate = actor.unit_id in world.basic_attack_target_ids_for_payload(opponent)
            if can_retaliate:
                self.play(world, return_fire)
            else:
                with self.assertRaises(core.ActionError):
                    world.perform_action(return_fire)
            result = dict(landing=location.to_dict(), north_defeated=killed_north, east_hp=opponent.current_hp,
                        paid_protection_opened=used_protection, east_mana=opponent.current_mana,
                        lethal_immediate_return=can_retaliate and actor.unit_id not in world.units,
                        actor_alive=actor.unit_id in world.units)
            if action == hand:
                self.assertEqual(result, dict(landing={'x': 5, 'y': 1}, north_defeated=True, east_hp=3,
                                              paid_protection_opened=False, east_mana=1, lethal_immediate_return=False, actor_alive=True))
            return result

        east_foil = finish(self.restore(), unsafe)
        self.assertEqual(east_foil, dict(landing={'x': 9, 'y': 5}, north_defeated=False, east_hp=3,
                                       paid_protection_opened=True, east_mana=0, lethal_immediate_return=True, actor_alive=False))
        expected = finish(board, hand)
        trial = self.restore()
        choice, candidates = self.standard(trial, trial.get_unit(owner.unit_id))
        actual = finish(trial, choice)
        self.evidence(manual=hand, manual_result=expected, legal_unsafe_wind=unsafe, real_unsafe_result=east_foil,
                      standard=choice, standard_result=actual, candidates=candidates)
        self.assertEqual({key: value for key, value in actual.items() if key != 'landing'},
                         {key: value for key, value in expected.items() if key != 'landing'})

