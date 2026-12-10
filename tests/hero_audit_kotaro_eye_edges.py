"""R209 native trait copying, expiry, and temporary movement authority."""

from hero_audit_ed_native_edges import EdNativeEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class KotaroEyeEdges(EdNativeEdges):
    def copy_trait(self, board, kotaro, donor, name):
        board.perform_action(self.skill(kotaro, 'kotaro_heaven_eye', target_unit_id=donor.unit_id))
        prompt = board.pending_damage_choice
        self.assertEqual(prompt['kind'], 'required_option_selection')
        labels = prompt['choice_context']['option_labels']
        choice = next(key for key, label in labels.items() if label == name)
        self.play(board, dict(type='damage_choice', unit_id=prompt['unit_id'], target_unit_id=choice))

    def real_borrowed_flight_crosses_units_only_until_the_second_owner_turn_end(self):
        kotaro, blocker, donor = (create_hero(code, side) for code, side in (
            ('excel_r209', 1), ('bard', 1), ('excel_r020', 2)))
        origin, far_bank = Position(4, 4), Position(6, 4)
        board = self.arena([(kotaro, (4, 4)), (blocker, (5, 4)), (donor, (9, 8))],
                           (kotaro, donor, blocker))
        board.blocked_cells.update((x, y) for x in range(3, 8) for y in (3, 5))
        self.assertTrue(donor.has_flying)
        with self.assertRaises(ActionError):
            board.perform_action(self.move(kotaro, far_bank.x, far_bank.y))
        ability = kotaro.get_skill('kotaro_heaven_eye')
        self.copy_trait(board, kotaro, donor, '飞行')
        bound = kotaro.get_status('天眼借特性')
        self.assertEqual((bound.duration, bound.borrowed.owner, ability.cooldown_remaining), (2, kotaro, 2))
        self.play(board, self.move(kotaro, far_bank.x, far_bank.y))
        self.assertEqual(kotaro.position, far_bank)
        self.advance(board, kotaro)
        self.assertEqual((bound.duration, ability.cooldown_remaining), (1, 1))
        self.assertFalse(ability.can_use(board, kotaro, self.skill(kotaro, ability.code, target_unit_id=donor.unit_id))[0])
        self.advance(board, donor)
        self.advance(board, kotaro)
        after = dict(position=kotaro.position.to_dict(), flying=kotaro.has_flying,
                     pass_units=board.unit_passes_through_units(kotaro), source_flight=donor.has_flying,
                     can_cross=origin in board.reachable_positions(kotaro, max_distance=3),
                     cooldown=ability.cooldown_remaining, status=kotaro.has_status('天眼借特性'))
        self.outcome(while_copying_real_crossing=True, after_real_expiry=after)
        self.assertEqual(after, dict(position=far_bank.to_dict(), flying=False, pass_units=False,
                                     source_flight=True, can_cross=False, cooldown=0, status=False))
        self.assertTrue(ability.can_use(board, kotaro, self.skill(kotaro, ability.code, target_unit_id=donor.unit_id))[0])

    def real_borrowed_overheal_ends_without_removing_hp_already_gained(self):
        kotaro, healer, donor = (create_hero(code, side) for code, side in (
            ('excel_r209', 1), ('bard', 1), ('doomlight_dragon', 2)))
        board = self.arena([(kotaro, (4, 4)), (healer, (4, 6)), (donor, (9, 8))],
                           (kotaro, donor, healer))
        kotaro.current_hp = kotaro.max_health = 10
        self.copy_trait(board, kotaro, donor, '超量生命')
        self.advance(board, healer)
        self.play(board, self.skill(healer, 'heal', target_unit_id=kotaro.unit_id))
        self.assertEqual((kotaro.current_hp, kotaro.allow_overheal), (10.25, True))
        self.advance(board, kotaro)
        self.advance(board, donor)
        self.assertFalse(kotaro.has_status('天眼借特性'))
        self.advance(board, healer)
        self.play(board, self.skill(healer, 'heal', target_unit_id=kotaro.unit_id))
        self.outcome(after_expiry_hp=kotaro.current_hp, after_expiry_permission=kotaro.allow_overheal,
                     donor_retains_permission=donor.allow_overheal)
        self.assertEqual((kotaro.current_hp, kotaro.allow_overheal, donor.allow_overheal),
                         (10.25, False, True))

    def gate_obeys_current_range_and_effects_follow_the_selected_knight_identity(self):
        kotaro, near_knight, far_knight, opposing_knight = (
            create_hero(code, side) for code, side in (
                ('excel_r209', 1), ('masamune', 1), ('masamune', 1), ('masamune', 2)))
        board = self.arena([(kotaro, (4, 4)), (near_knight, (5, 5)), (far_knight, (8, 4)),
                            (opposing_knight, (4, 5))], (kotaro, opposing_knight, near_knight, far_knight))
        kotaro.current_mana = 0
        gate = kotaro.get_skill('kotaro_fantian_gate')
        enemy = self.skill(kotaro, gate.code, target_unit_id=opposing_knight.unit_id)
        other = self.skill(kotaro, gate.code, target_unit_id=far_knight.unit_id)
        marked = gate.preview(board, kotaro)['target_unit_ids']
        can_use = gate.can_use(board, kotaro, enemy)[0]
        rejects_remote = not gate.can_use(board, kotaro, other)[0]
        mount = board.mounted_unit_for(opposing_knight)
        old_stats = [opposing_knight.stat(stat) for stat in ('attack', 'defense', 'speed')]
        if can_use:
            self.play(board, enemy)
        new_stats = [opposing_knight.stat(stat) for stat in ('attack', 'defense', 'speed')]
        mount_received = mount is not None and mount.has_status('樊天门')
        self.outcome(near_friendly_listed=near_knight.unit_id in marked, near_enemy_listed=opposing_knight.unit_id in marked,
                     rejects_remote=rejects_remote, mount_received=mount_received,
                     enemy_stat_changes=[after-before for before, after in zip(old_stats, new_stats)],
                     is_ultimate=gate.is_ultimate, spent=gate.uses_this_battle)
        self.assertCountEqual(marked, [near_knight.unit_id, opposing_knight.unit_id])
        self.assertTrue(rejects_remote)
        self.assertTrue(gate.is_ultimate)
        self.assertFalse(mount_received)
        self.assertEqual(new_stats, [old+1 for old in old_stats])
        self.assertEqual((gate.uses_this_battle, kotaro.current_mana), (1, 0))
        other_in_range = self.skill(kotaro, gate.code, target_unit_id=near_knight.unit_id)
        with self.assertRaises(ActionError):
            board.perform_action(other_in_range)
        self.assertFalse(near_knight.has_status('樊天门'))
        for _ in range(3):
            self.advance(board, kotaro)
            self.advance(board, opposing_knight)
        self.assertEqual([opposing_knight.stat(stat) for stat in ('attack', 'defense', 'speed')], new_stats)
        self.assertTrue(opposing_knight.has_status('樊天门'))
        self.assertEqual(gate.uses_this_battle, 1)

    def one_heart_can_be_declared_against_adjacent_allied_unit(self):
        kotaro, ally, reserve = (create_hero(code, side) for code, side in (
            ('excel_r209', 1), ('bard', 1), ('bard', 2)))
        board = self.arena([(kotaro, (4, 4)), (ally, (5, 4)), (reserve, (9, 8))], (kotaro, reserve, ally))
        ally.current_hp = ally.max_health = 8
        ally.base_stats.defense = 2
        kotaro.base_stats.attack = 4
        blade = kotaro.get_skill('kotaro_one_heart_blade')
        action = self.skill(kotaro, blade.code, target_unit_id=ally.unit_id)
        legal = blade.can_use(board, kotaro, action)[0]
        if legal:
            self.play(board, action)
        self.outcome(legal=legal, ally_hp=ally.current_hp, cooldown=blade.cooldown_remaining)
        self.assertEqual((legal, ally.current_hp, blade.cooldown_remaining), (True, 7, 4))

    def eye_can_reference_a_distant_general_but_not_an_actual_imitation_summon(self):
        kotaro, creator, donor = (create_hero(code, side) for code, side in (
            ('excel_r209', 1), ('excel_r076', 2), ('bard', 2)))
        board = self.arena([(kotaro, (3, 3)), (creator, (8, 6)), (donor, (7, 6))],
                           (creator, kotaro, donor))
        self.play(board, self.skill(creator, 'left_right_summon'))
        replica = next(unit for unit in board.all_units() if unit.summoner_id == creator.unit_id)
        self.assertTrue(replica.is_summon)
        self.assertIn('原地回复', [trait.name for trait in replica.traits])
        self.advance(board, kotaro)
        ability = kotaro.get_skill('kotaro_heaven_eye')
        preview = ability.preview(board, kotaro)['target_unit_ids']
        attempt = self.skill(kotaro, ability.code, target_unit_id=replica.unit_id)
        offered = ability.can_use(board, kotaro, attempt)[0]
        if offered:
            self.copy_trait(board, kotaro, replica, '原地回复')
        else:
            with self.assertRaises(ActionError):
                board.perform_action(attempt)
            self.copy_trait(board, kotaro, donor, '原地回复')
        self.outcome(visible_imitation_offered=offered, visible_imitation_listed=replica.unit_id in preview,
                     visible_distant_general_listed=donor.unit_id in preview,
                     source_is_real_general=kotaro.get_status('天眼借特性').source_unit_id == donor.unit_id)
        self.assertNotIn(replica.unit_id, preview)
        self.assertFalse(offered)
        self.assertIn(donor.unit_id, preview)
        self.assertEqual(kotaro.get_status('天眼借特性').source_unit_id, donor.unit_id)

    def one_heart_blocks_formal_target_and_support_reactions_but_keeps_other_damage_limits(self):
        def scenario():
            kotaro, target, support = (create_hero(code, side) for code, side in (
                ('excel_r209', 1), ('bard', 2), ('excel_r165', 2)))
            board = self.arena([(kotaro, (5, 5)), (target, (6, 5)), (support, (8, 5))], (kotaro, target, support))
            kotaro.base_stats.attack, target.base_stats.defense = 4, 3
            target.current_hp = target.max_health = 8
            target.current_mana = support.current_mana = 2
            return board, kotaro, target, support

        board, source, target, support = scenario()
        board.perform_action(self.strike(source, target))
        pending = board.pending_chain
        self.assertIn('protection', {option.action_code for option in pending.options_by_unit[target.unit_id]})
        self.assertIn('light_wall', {option.action_code for option in pending.options_by_unit[support.unit_id]})
        self.settle(board)

        board, source, target, support = scenario()
        direct_blade = self.skill(source, 'kotaro_one_heart_blade', target_unit_id=target.unit_id)
        board.perform_action(direct_blade)
        self.assertIsNone(board.pending_chain)
        self.assertEqual((target.current_hp, target.current_mana, support.current_mana), (7, 2, 2))

        source, quota = create_hero('excel_r209', 1), create_hero('excel_r367', 2)
        board = self.arena([(source, (5, 5)), (quota, (6, 5))], (source, quota))
        source.base_stats.attack, quota.base_stats.defense = 4, 3
        quota.current_hp = quota.max_health = 10
        self.play(board, self.strike(source, quota))
        self.play(board, self.strike(source, quota))
        self.assertEqual(quota.current_hp, 8)
        sword = self.skill(source, 'kotaro_one_heart_blade', target_unit_id=quota.unit_id)
        self.play(board, sword)
        self.assertEqual((quota.current_hp, source.get_skill('kotaro_one_heart_blade').cooldown_remaining), (8, 4))
        self.outcome(real_defender_and_support_reactions_in_control=True, neither_on_blade=True,
                     blade_did_not_bypass_native_damage_cap=True, actual_landed_target_hp=target.current_hp)

    def eye_lists_native_traits_without_a_real_temporary_borrow_from_its_donor(self):
        kotaro, donor, bard = (create_hero(code, side) for code, side in (
            ('excel_r209', 1), ('excel_r209', 2), ('bard', 1)))
        board = self.arena([(kotaro, (3, 3)), (donor, (8, 6)), (bard, (7, 6))], (donor, kotaro, bard))
        self.copy_trait(board, donor, bard, '原地回复')
        self.advance(board, kotaro)
        kotaro.current_mana = 0
        self.assertTrue(donor.has_status('天眼借特性'))
        self.assertIn('原地回复', [trait.name for trait in donor.iter_components()])
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(kotaro, 'kotaro_heaven_eye', target_unit_id=bard.unit_id))
        board.perform_action(self.skill(kotaro, 'kotaro_heaven_eye', target_unit_id=donor.unit_id))
        prompt = board.pending_damage_choice
        labels = prompt['choice_context']['option_labels']
        self.assertCountEqual(list(labels.values()), [trait.name for trait in donor.traits])
        self.assertNotIn('原地回复', labels.values())
        chosen = next(index for index, name in labels.items() if name == '龙眼挡开')
        self.play(board, dict(type='damage_choice', unit_id=prompt['unit_id'], target_unit_id=chosen))
        current = kotaro.get_status('天眼借特性')
        self.assertEqual((current.borrowed.name, current.borrowed.owner), ('龙眼挡开', kotaro))
        self.assertEqual((kotaro.current_mana, kotaro.get_skill('kotaro_heaven_eye').cooldown_remaining), (0, 2))
        self.assertTrue(donor.has_status('天眼借特性'))
        self.outcome(donor_has_live_temporary_trait=True, native_only_choice=list(labels.values()),
                     temporary_trait_not_offered=True)
