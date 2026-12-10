"""R212 preserves a real Roar recovery when spent counters cannot produce another hit."""

from hero_audit_honda_core_hold import HondaCoreHold
from hero_audit_honda_choices import Position, core, create_hero


class HondaRoarHold(HondaCoreHold):
    def standard_saves_near_full_roar_for_a_later_real_ranged_hit(self):
        owner, sealer, injury, starter, reserve = (create_hero(code, side) for code, side in (
            ('excel_r212', 1), ('excel_r070', 2), ('bard', 2), ('bard', 2), ('bard', 2)))
        board = self.board([(owner, 4, 9), (sealer, 4, 13), (injury, 11, 5), (starter, 6, 9), (reserve, 14, 14)],
                           (sealer, owner, injury, starter, reserve), total=31)
        owner.current_hp = owner.max_health = 8
        sealer.base_stats.attack = 4
        injury.current_mana, injury.base_stats.attack = 0, 6
        starter.current_hp, starter.current_mana, starter.base_stats.defense = 0.5, 0, 4
        body = set(board.unit_cells(owner))
        seal_skill = sealer.get_skill('heaven_punishment')
        safe_pattern = next(cells for cells in seal_skill.patterns(board, sealer)
                            if len(body.intersection(cells)) == 1 and starter.position not in cells)
        release_code = 'honda_limit_release'
        self.play(board, self.skill(sealer, 'heaven_punishment', cells=[cell.to_dict() for cell in safe_pattern],
                                   target_unit_id=owner.unit_id, disabled_skill_code=release_code))
        self.assertEqual(owner.current_hp, 7.75)
        self.assertTrue(any(getattr(status, 'skill_code', '') == release_code for status in owner.statuses))
        self.advance(board, owner)
        self.play(board, self.drill(owner, 6, 9))
        self.assertNotIn(starter.unit_id, board.units)
        self.assertEqual(len(board.all_units()), 30)
        self.play(board, self.charge(owner, 0, -1))
        self.assertEqual(owner.position, Position(4, 5))
        self.play(board, self.movement(owner, Position(4, 4)))
        for code in ('strong_drill', 'sengoku_charge'):
            self.assertEqual(owner.get_skill(code).uses_this_turn, 1)
        self.assertEqual((owner.normal_move_actions_used, owner.current_hp), (1, 7.75))
        self.assertFalse(owner.get_skill(release_code).can_use(board, owner)[0])
        actual_enemy_ids = {enemy.unit_id for enemy in board.enemy_units(owner.player_id)}
        self.assertTrue(actual_enemy_ids)
        self.assertTrue(all(board.distance_between_units(owner, board.get_unit(uid)) > 5 for uid in actual_enemy_ids))
        self.assertFalse(actual_enemy_ids.intersection(board.basic_attack_target_ids_for_payload(owner)))
        roar = self.skill(owner, 'sengoku_roar')
        self.assertTrue(owner.get_skill('sengoku_roar').can_use(board, owner, roar)[0])
        self.save_board(board, owner, '天罚已在真实上一轮封住解除，当前本多7.75/8血。强钻、四步突进与普通移动已实际用完。剩余敌人都超出刷新后五格最大攻击距离，下一敌方轮可真实移动射中本多。')

        def finish(world, first):
            source, attacker = world.get_unit(owner.unit_id), world.get_unit(injury.unit_id)
            if first.get('type') == 'end_turn':
                self.play(world, first)
                self.assertIs(world.current_turn_unit(), attacker)
            else:
                self.play(world, first)
                self.advance(world, attacker)
            before_hit = source.current_hp
            self.play(world, self.movement(attacker, Position(9, 5)))
            self.assertIn(source.unit_id, world.basic_attack_target_ids_for_payload(attacker))
            self.play(world, self.strike(attacker, source))
            after_hit = source.current_hp
            self.assertEqual(before_hit - after_hit, 1)
            self.advance(world, source)
            healed_later = source.get_skill('sengoku_roar').can_use(world, source, roar)[0]
            if healed_later:
                self.play(world, roar)
            else:
                with self.assertRaises(core.ActionError):
                    world.perform_action(roar)
            return dict(hp_before_real_hit=before_hit, hp_after_real_hit=after_hit,
                        can_recover_after_injury=healed_later, hp_after_recovery_attempt=source.current_hp)

        early = finish(self.restore(), roar)
        self.assertEqual(early, dict(hp_before_real_hit=8, hp_after_real_hit=7,
                                     can_recover_after_injury=False, hp_after_recovery_attempt=7))
        retain = dict(type='end_turn', unit_id=owner.unit_id)
        expected = finish(board, retain)
        self.assertEqual(expected, dict(hp_before_real_hit=7.75, hp_after_real_hit=6.75,
                                        can_recover_after_injury=True, hp_after_recovery_attempt=8))
        trial = self.restore()
        choice, rows = self.standard(trial, trial.get_unit(owner.unit_id))
        self.evidence(manual=retain, manual_result=expected, early_roar=roar,
                      actual_early_roar_result=early, standard=choice, candidates=rows)
        actual = finish(trial, choice)
        self.evidence(manual=retain, manual_result=expected, early_roar=roar,
                      actual_early_roar_result=early, standard=choice, standard_result=actual, candidates=rows)
        self.assertEqual(actual, expected)

