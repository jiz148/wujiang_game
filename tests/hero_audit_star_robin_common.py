"""R202 native Pierce and Harden choices and its field-granted free Pierce."""

from types import SimpleNamespace

from hero_audit_star_robin_choices import Position, StarRobinChoices, create_hero
from wujiang.tactical.engine import core
from wujiang.tactical.rooms.synergy import synergy_counts
from wujiang.tactical.rooms.synergy_effects import SynergyField


class StarRobinCommonChoices(StarRobinChoices):
    @staticmethod
    def bond_entries(heroes, keys):
        pieces = [SimpleNamespace(code=unit.hero_code) for unit in heroes]
        tags = {unit.hero_code: {key: getattr(unit, key) for key in ('attribute', 'race', 'role')} for unit in heroes}
        return [entry for entry in synergy_counts(pieces, tags) if (entry['category'], entry['name']) in keys]

    def standard_paid_pierce_handles_foes_that_ignore_star_attacks(self):
        self.pierce_comparison(sword_grant=False)

    def three_real_swords_grant_a_separate_free_pierce_that_standard_uses(self):
        self.pierce_comparison(sword_grant=True)

    def pierce_comparison(self, *, sword_grant):
        robin = create_hero('excel_r202', 1)
        first, second, foil, reserve = [create_hero('bard', 2) for _ in range(4)]
        pieces = [(robin, 5, 5), (first, 4, 5), (second, 3, 5), (foil, 6, 5), (reserve, 5, 0)]
        swords = [create_hero('excel_r' + number, 1) for number in ('041', '047', '055')] if sword_grant else []
        pieces.extend((unit, 8 + index * 2, 9) for index, unit in enumerate(swords))
        board = self.board(pieces, (robin, first, second, foil, reserve))
        native, granted = 'pierce', 'chess_synergy_pierce'
        active = None
        self.assertNotIn(granted, robin.skill_map())
        if sword_grant:
            keys = {('role', '剑士')}
            below, = self.bond_entries([robin, *swords[:2]], keys)
            active, = self.bond_entries([robin, *swords], keys)
            self.assertEqual((robin.role, below['count'], below['tier'], active['count'], active['tier']),
                             ('狂战', 2, 0, 3, 1))
            field = SynergyField({1: [active]})
            board.add_field_effect(field)
            field.apply_initial(board)
            self.assertNotIn(granted, first.skill_map())
            self.assertEqual((robin.get_skill(granted).mana_cost, robin.get_skill(granted).max_uses_per_turn), (0, 1))
        code = granted if sword_grant else native
        robin.current_mana, robin.cannot_move = (0 if sword_grant else 1.5), True
        for foe in (first, second, foil, reserve):
            foe.current_mana = 0
        for foe in (first, second):
            foe.current_hp = 0.25
            foe.base_stats.defense = 4
            foe.physical_immunity = True
        foil.current_hp, foil.max_health, foil.base_stats.defense = 4, 4, 4
        foil.physical_immunity = True
        foil.shields = 1

        west = [first.position.to_dict(), second.position.to_dict()]
        east = [foil.position.to_dict(), dict(x=7, y=5)]
        hand = self.skill(robin, code, cells=west)
        counter = self.square(robin, Position(3, 5))
        self.assertCountEqual(board.build_queued_action(counter).target_unit_ids, [first.unit_id, second.unit_id])
        if sword_grant:
            with self.assertRaises(core.ActionError):
                board.perform_action(self.skill(robin, native, cells=west))
        self.save_board(board, robin, '西边两名物免残血且无魔免；普通方阵不能杀伤，穿刺可以实杀两人。',
                        granted_from_swords=sword_grant, sponsors=[unit.hero_code for unit in swords])

        def settle(world, action):
            source = world.get_unit(robin.unit_id)
            self.assertEqual((action.get('type'), action.get('unit_id'), action.get('skill_code')),
                             ('skill', source.unit_id, code))
            self.assertCountEqual(world.build_queued_action(action).target_unit_ids, [first.unit_id, second.unit_id])
            self.play(world, action)
            self.assertTrue(all(unit.unit_id not in world.units for unit in (first, second)))
            expected_native_uses = 0 if sword_grant else 1
            self.assertEqual((source.current_mana, source.attacks_used, source.stat('defense'),
                              source.get_skill(native).uses_this_turn), (0, 0, 7, expected_native_uses))
            if sword_grant:
                self.assertEqual(source.get_skill(granted).uses_this_turn, 1)
                source.gain_mana(1.5)
                with self.assertRaises(core.ActionError):
                    world.perform_action(self.skill(source, granted, cells=east))
                self.play(world, self.skill(source, native, cells=east))
                target = world.get_unit(foil.unit_id)
                self.assertEqual((source.current_mana, source.get_skill(native).uses_this_turn, target.current_hp,
                                  target.total_shields()), (0, 1, 4, 0))
                self.advance(world, source)
                self.assertTrue(source.get_skill(granted).can_use(
                    world, source, self.skill(source, granted, cells=east))[0])
            return dict(double_defeat=True, native_uses=expected_native_uses, protected_enemy_foil=foil.unit_id)

        bypass = self.restore()
        self.play(bypass, counter)
        self.assertEqual([bypass.get_unit(foe.unit_id).current_hp for foe in (first, second)], [0.25, 0.25])
        expected = settle(board, hand)
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, ordinary=counter, standard=picked, sword_grant=active)
        actual = settle(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, ordinary=counter, standard=picked,
                      standard_result=actual, sword_grant=active)

    def standard_harden_sustains_three_legal_incoming_turns_better_than_one_protection(self):
        robin = create_hero('excel_r202', 1)
        enemies = [create_hero('bard', 2) for _ in range(3)]
        pieces = [(robin, 5, 5), (enemies[0], 0, 5), (enemies[1], 5, 0), (enemies[2], 0, 0)]
        board = self.board(pieces, (robin, *enemies))
        robin.current_hp, robin.current_mana, robin.cannot_move = 0.5, 1, True
        for foe in enemies:
            foe.current_mana, foe.base_stats.attack, foe.base_stats.attack_range = 0, 4, 5
        for target in board.enemy_units(robin.player_id):
            target.current_mana = 0
        self.assertFalse(board.basic_attack_target_ids_for_payload(robin))
        hand = self.skill(robin, 'harden')
        self.save_board(board, robin, '三名攻4敌将连续三个真实回合均可攻击罗宾。1魔硬化都减伤，保护则只能挡一个回合。')

        funded = self.restore()
        source = funded.get_unit(robin.unit_id)
        source.current_mana = 2
        self.play(funded, hand)
        with self.assertRaises(core.ActionError):
            funded.perform_action(hand)
        self.assertEqual((source.current_mana, source.get_skill('harden').uses_this_turn,
                          source.stat('defense')), (1, 1, 6))

        def attacks(world, *, use_protection):
            source = world.get_unit(robin.unit_id)
            remaining = []
            for index, unit in enumerate(enemies):
                foe = world.get_unit(unit.unit_id)
                self.advance(world, foe)
                incoming = self.strike(foe, source)
                declaration = world.build_queued_action(incoming)
                self.assertEqual(declaration.target_unit_ids, [source.unit_id])
                world.perform_action(incoming)
                if index == 0 and use_protection:
                    self.assertEqual(world.pending_chain.current_unit_id(), source.unit_id)
                    self.play(world, self.guard(source))
                else:
                    self.settle(world)
                remaining.append(source.current_hp)
            return remaining

        control = self.restore()
        skipped = attacks(control, use_protection=True)
        self.assertEqual(skipped, [0.5, 0.25, 0])
        self.assertNotIn(robin.unit_id, control.units)

        def settle(world, selected):
            source = world.get_unit(robin.unit_id)
            self.assertEqual((selected.get('type'), selected.get('unit_id'), selected.get('skill_code')),
                             ('skill', source.unit_id, 'harden'))
            self.play(world, selected)
            self.assertEqual((source.current_mana, source.stat('defense'), source.get_status('变硬').duration), (0, 6, 2))
            remaining = attacks(world, use_protection=False)
            self.assertEqual(remaining, [0.375, 0.25, 0.125])
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬').duration), (6, 1))
            source.gain_mana(1)
            with self.assertRaises(core.ActionError):
                world.perform_action(hand)
            self.advance(world, source)
            self.assertEqual((source.stat('defense'), source.get_status('变硬')), (5, None))
            source.gain_mana(1)
            self.play(world, hand)
            self.assertEqual(source.stat('defense'), 6)
            return dict(hp=remaining, second_owner_start_expired=True, could_recast=True)

        expected = settle(board, hand)
        trial = self.restore()
        picked = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, protect_only_hp=skipped, standard=picked)
        actual = settle(trial, picked)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, protect_only_hp=skipped, standard=picked, standard_result=actual)
