"""R211 known own sunlight changes the real preference between two blast areas."""

from hero_audit_lucun_wall_choices import create_hero
from hero_audit_lucun_wheel_choices import LucunWheelChoices, Position
from wujiang.tactical.heroes.golden_wheel_lucun import WheelBurnArea, WheelSunlight


class LucunBlastWeather(LucunWheelChoices):
    def standard_wheel_blast_values_its_real_sunny_power_when_choosing_three_kills(self):
        owner, west = (create_hero(code, side) for code, side in (('excel_r211', 1), ('bard', 2)))
        east = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(owner, 8, 4), (west, 2, 7)]
        pieces.extend((enemy, 13 + index, 7) for index, enemy in enumerate(east))
        board = self.board(pieces, (owner, west, *east), total=29)
        wheel = self.actual_summon(board, owner, Position(7, 5))
        self.prepare_wheel(board, owner, wheel)
        self.assertEqual(len(board.all_units()), 30)
        owner.cannot_move = owner.cannot_attack = True
        for enemy in east:
            enemy.current_hp, enemy.max_health, enemy.base_stats.defense, enemy.current_mana = 0.5, 8, 5, 0
        west.current_hp, west.max_health, west.base_stats.defense, west.current_mana = 1, 8, 1, 0
        skill = wheel.get_skill('sun_wheel_blast')
        sunny = next(field for field in board.field_effects if isinstance(field, WheelSunlight))
        self.assertEqual((sunny.source_unit_id, sunny.attack_power_delta(board, wheel)), (wheel.unit_id, 1))
        hand = self.blast(wheel, 12, 4)
        decoy = self.blast(wheel, 1, 5)
        clustered = board.build_queued_action(hand)
        isolated = board.build_queued_action(decoy)
        self.assertTrue(set(clustered.target_cells).isdisjoint(isolated.target_cells))
        self.assertCountEqual(clustered.target_unit_ids, [enemy.unit_id for enemy in east])
        self.assertEqual(isolated.target_unit_ids, [west.unit_id])
        self.assertEqual(len(clustered.target_cells), 16)
        self.assertEqual(len(isolated.target_cells), 16)
        self.save_board(board, wheel, '正式日轮自带烈日。目标东三为守5半血，西一守1一血。两块合法4×4互不相交。')

        # The public rule predicts a quarter each at base power and a half in
        # sunlight. Replaying the exact eastern cells on a genuine unlit control
        # distinguishes that promotion from chance, attack buffs or kill weights.
        unlit = self.restore()
        unlit.remove_field_effect(next(field for field in unlit.field_effects if isinstance(field, WheelSunlight)))
        self.play(unlit, hand)
        no_sun = [unlit.get_unit(enemy.unit_id).current_hp for enemy in east]
        self.assertEqual(no_sun, [0.25, 0.25, 0.25])
        west_control = self.restore()
        self.play(west_control, decoy)
        self.assertNotIn(west.unit_id, west_control.units)
        self.assertEqual([west_control.get_unit(enemy.unit_id).current_hp for enemy in east], [0.5] * 3)

        def finish(world, action):
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', wheel.unit_id, skill.code))
            queued = world.build_queued_action(action)
            self.play(world, action)
            remaining = {enemy.unit_id: (world.get_unit(enemy.unit_id).current_hp
                                        if enemy.unit_id in world.units else 0)
                         for enemy in (*east, west)}
            burn = [field for field in world.field_effects if isinstance(field, WheelBurnArea)]
            self.assertEqual(len(burn), 1)
            self.assertCountEqual(burn[0].affected_cells(world), queued.target_cells)
            return dict(declared=sorted(queued.target_unit_ids), actual_hp=remaining,
                        actual_kills=sum(hp == 0 for hp in remaining.values()),
                        post_cast_cooldown_used=world.get_unit(wheel.unit_id).get_skill(skill.code).uses_this_turn)

        expected = finish(board, hand)
        self.assertEqual(expected['actual_kills'], 3)
        self.assertEqual(expected['actual_hp'][west.unit_id], 1)
        trial = self.restore()
        selected, candidates = self.standard(trial, trial.get_unit(wheel.unit_id))
        controls = dict(removed_sunlight_east_hp=no_sun, actual_west_foil=decoy, west_foil_kills=1,
                        base_power=4, own_sunlight_delta=1)
        self.evidence(manual=hand, manual_result=expected, standard=selected, relevant_candidates=candidates,
                      **controls)
        actual = finish(trial, selected)
        self.evidence(manual=hand, manual_result=expected, standard=selected, standard_result=actual,
                      relevant_candidates=candidates, **controls)
        self.assertEqual(actual, expected)
