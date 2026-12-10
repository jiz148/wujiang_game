"""R216's live Leopard Man grant, full landing footprint and Standard choice."""

from pathlib import Path
from time import perf_counter, process_time

from hero_audit_frost_dragon_choices import FrostDragonChoices, Position, core, create_hero
from wujiang.tools.ai_stress import atomic_json


class FrostDragonTravel(FrostDragonChoices):
    def standard_uses_actual_companion_travel_to_land_full_body_and_open_a_kill(self):
        dragon = create_hero('excel_r216', 1)
        donor = create_hero('excel_r061', 1)
        victim, reserve = [create_hero('bard', 2) for _ in range(2)]
        code = 'companion_travel'
        self.assertNotIn(code, dragon.skill_map())
        board = self.frosted_board([(dragon, 0, 4), (donor, 8, 4), (victim, 13, 4), (reserve, 16, 13)],
                                   (dragon, victim, donor, reserve))
        dragon.current_mana = donor.current_mana = 0
        victim.current_hp, victim.base_stats.defense, victim.current_mana = 0.5, 3, 0
        reserve.current_mana = 0
        good, poor, blocked = Position(9, 4), Position(7, 5), Position(9, 3)
        board.blocked_cells.update({(10, 3), (9, 6)})
        self.assertIn(code, dragon.skill_map())
        self.assertNotIn(code, donor.skill_map())

        def travel(destination):
            return self.skill(dragon, code, target_unit_id=donor.unit_id,
                              dest_x=destination.x, dest_y=destination.y)

        hand, fallback, invalid = (travel(cell) for cell in (good, poor, blocked))
        attack = self.strike(dragon, victim)
        self.assertEqual(board.distance_between_units(dragon, donor), 7)
        with self.assertRaises(core.ActionError):
            board.perform_action(hand)
        self.play(board, dict(type='move', unit_id=dragon.unit_id, x=1, y=4))
        self.assertEqual((dragon.normal_move_actions_used, board.distance_between_units(dragon, donor)), (1, 6))
        self.assertTrue(board.unit_target_in_range_and_line(dragon, donor, 6))
        self.assertNotIn(victim.unit_id, board.basic_attack_target_ids_for_payload(dragon))
        grant = dragon.get_skill(code)
        preview = grant.preview(board, dragon)
        self.assertEqual((preview['selection']['mode'], preview['target_unit_ids']),
                         ('unit_then_destination', [donor.unit_id]))
        self.assertCountEqual(preview['destinations_by_target'][donor.unit_id], [good.to_dict(), poor.to_dict()])
        self.assertNotIn((blocked.x, blocked.y), board.blocked_cells)
        self.assertFalse(board.is_occupied(blocked))
        self.assertIn(Position(10, 3), dragon.footprint_cells_at(blocked))
        with self.assertRaises(core.ActionError):
            board.perform_action(invalid)
        self.assertEqual((dragon.position, dragon.current_mana, grant.uses_this_turn), (Position(1, 4), 0, 0))
        self.save_board(board, dragon, '30单位。冰龙从范7实走到范6，正规移动已用。两个合法同行落格中只有东侧能接普攻击破，另一个空锚点因身体第二格撞墙不能提交。')

        alternate = self.restore()
        self.play(alternate, fallback)
        other_landing = alternate.get_unit(dragon.unit_id)
        self.assertEqual(other_landing.position, poor)
        with self.assertRaises(core.ActionError):
            alternate.perform_action(attack)

        def settle(world, action):
            source = world.get_unit(dragon.unit_id)
            local_grant = source.get_skill(code)
            self.assertEqual((action.get('type'), action.get('skill_code'), action.get('target_unit_id')),
                             ('skill', code, donor.unit_id))
            self.play(world, action)
            self.assertEqual((source.position, source.current_mana, source.normal_move_actions_used,
                              source.normal_move_steps_used, local_grant.uses_this_turn), (good, 0, 1, 1, 1))
            body = world.unit_cells(source)
            self.assertCountEqual(body, [Position(x, y) for y in (4, 5) for x in (9, 10)])
            self.assertIn(victim.unit_id, world.basic_attack_target_ids_for_payload(source))
            with self.assertRaises(core.ActionError):
                world.perform_action(fallback)
            self.play(world, attack)
            self.assertNotIn(victim.unit_id, world.units)
            return dict(landing=source.position.to_dict(), body=[cell.to_dict() for cell in body],
                        attack_target=victim.unit_id, attacks_used=source.attacks_used, defeated=True,
                        mana=source.current_mana, ordinary_walk_uses=source.normal_move_actions_used)

        manual = settle(board, hand)
        trial = self.restore()
        wall, cpu = perf_counter(), process_time()
        chosen, candidates = self.standard(trial, trial.get_unit(dragon.unit_id))
        elapsed = [(perf_counter() - wall) * 1000, (process_time() - cpu) * 1000]
        self.evidence(manual=hand, manual_result=manual, other_legal_landing=poor.to_dict(),
                      clear_anchor_but_blocked_body=blocked.to_dict(), standard=chosen, candidates=candidates)
        self.assertIsNotNone(chosen)
        actual = settle(trial, chosen)
        self.assertEqual(actual, manual)
        self.evidence(manual=hand, manual_result=manual, other_legal_landing=poor.to_dict(),
                      clear_anchor_but_blocked_body=blocked.to_dict(), standard=chosen, standard_result=actual,
                      candidates=candidates)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=30, seed=self.audit_spec['seed'],
                    candidates=len(candidates), verified_components=[code], choice=chosen,
                    samples_wall_cpu_ms=[elapsed], selection='完整标准实际选结伴而行东侧合法四格落点，保留一次普通移动收据并接正式普攻击破。'))
