"""R207 fixed aftershock territory and one reaction opportunity per Thunder effect."""

from hero_audit_kamp_native_edges import KampNativeEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_hero


class KampAftershockGeometry(KampNativeEdges):
    def aftershock_centers_on_the_actual_caster_after_reaction_displacement(self):
        kamp, target, new_friend, old_friend = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('excel_r162', 2), ('bard', 1), ('bard', 1)))
        board = self.arena([(kamp, (5, 5)), (target, (8, 5)), (new_friend, (1, 5)), (old_friend, (8, 8))],
                           (kamp, target, new_friend, old_friend))
        self.healthy((kamp, target, new_friend, old_friend))
        kamp.current_mana, target.current_mana = 2, 1
        blast = self.skill(kamp, 'kamp_lightning_blast', cells=[dict(x=x, y=y)
                           for x in (7, 8, 9) for y in (4, 5, 6)])
        board.perform_action(blast)
        self.assertEqual(board.pending_chain.current_unit_id(), target.unit_id)
        self.assertFalse(board.move_unit(kamp, Position(4, 5), via_skill=True, forced=True,
                                         max_distance=1).cancelled)
        self.settle(board)
        self.outcome(actual_caster=kamp.position.to_dict(), hp=[unit.current_hp for unit in (new_friend, old_friend)])
        self.assertEqual(kamp.position, Position(4, 5))
        self.assertEqual((new_friend.current_hp, old_friend.current_hp), (15, 16))

    def actual_leap_centers_one_frozen_aftershock_with_real_boundary_evasion(self):
        def replay(outside):
            kamp, old_friend, edge_friend, evader, stays, entrant, edge_out = (
                create_hero(code, side) for code, side in (
                    ('excel_r207', 1), ('bard', 1), ('excel_r162', 1), ('excel_r162', 2),
                    ('bard', 2), ('bard', 2), ('bard', 1)))
            leap_from, leap_to = Position(5, 5), Position(8, 5)
            board = self.arena(
                [(kamp, (5, 5)), (old_friend, (2, 5)), (edge_friend, (11, 8)),
                 (evader, (11, 5)), (stays, (10, 6)), (entrant, (12, 6)), (edge_out, (12, 8))],
                (kamp, evader, stays, entrant, old_friend, edge_friend, edge_out),
            )
            all_pieces = (kamp, old_friend, edge_friend, evader, stays, entrant, edge_out)
            self.healthy(all_pieces)
            kamp.current_mana, edge_friend.current_mana, evader.current_mana = 1, 1, 1
            leap = self.skill(kamp, 'fly_leap', **leap_to.to_dict())
            self.assertEqual(kamp.position, leap_from)
            board.perform_action(leap)
            for _ in range(12):
                pending = board.pending_chain
                self.assertIsNotNone(pending)
                if pending.queued_action.display_name == '雷电余波' and pending.current_unit_id() == evader.unit_id:
                    break
                board.perform_action({'type': 'chain_skip'})
            else:
                self.fail('余波边界受体没有真实回避窗口')
            self.assertEqual((kamp.position, kamp.current_mana), (leap_to, 0))
            self.assertIn('evasion', {option.action_code for option in pending.options_by_unit[evader.unit_id]})
            self.assertNotIn('evasion', {option.action_code
                                        for option in pending.options_by_unit.get(edge_friend.unit_id, [])})
            self.assertEqual((leap_from.distance_to(old_friend.position), leap_to.distance_to(old_friend.position)),
                             (3, 6))
            self.assertEqual((leap_to.distance_to(edge_friend.position), leap_to.distance_to(edge_out.position)),
                             (3, 4))
            self.assertEqual(leap_to.distance_to(entrant.position), 4)
            entered = Position(11, 6)
            controlled_move = board.move_unit(entrant, entered, via_skill=True, forced=True, max_distance=1)
            self.assertFalse(controlled_move.cancelled)
            self.assertEqual(entrant.position, entered)
            self.assertIs(board.pending_chain, pending)
            landing = Position(12, 5) if outside else Position(11, 4)
            self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion',
                                  **landing.to_dict()))
            self.assertEqual((evader.position, evader.current_mana), (landing, 0.5))
            return dict(
                source=kamp.position.to_dict(), recipient_landing=landing.to_dict(),
                landing_distance=leap_to.distance_to(landing), entrant=entrant.position.to_dict(),
                hp=[unit.current_hp for unit in all_pieces],
                shock_log=[line for line in board.logs if '雷电余波' in line],
            )

        escaped, remains = replay(True), replay(False)
        self.outcome(escaped=escaped, remains_inside=remains)
        self.assertEqual((escaped['landing_distance'], remains['landing_distance']), (4, 3))
        # caster, old-area friend, diagonal new edge friend, evader, current enemy, late entrant, outside friend
        self.assertEqual(escaped['hp'], [16, 16, 15, 16, 15, 16, 16])
        self.assertEqual(remains['hp'], [16, 16, 15, 15, 15, 16, 16])

    def thunder_only_offers_one_reaction_to_its_one_real_seal_effect(self):
        def replay(evade):
            kamp, target = create_hero('excel_r207', 1), create_hero('excel_r162', 2)
            board = self.arena([(kamp, (4, 4)), (target, (8, 4))], (kamp, target))
            self.healthy((kamp, target))
            target.current_mana = 1
            spell = self.skill(kamp, 'kamp_thunder_seal', target_unit_id=target.unit_id)
            board.perform_action(spell)
            windows = []
            while board.pending_chain is not None:
                chain = board.pending_chain
                action = chain.queued_action
                options = [option.action_code for option in chain.options_by_unit.get(target.unit_id, [])]
                if 'evasion' in options:
                    self.assertEqual(chain.current_unit_id(), target.unit_id)
                    self.assertEqual(action.target_unit_ids, [target.unit_id])
                    windows.append([action.action_type, action.display_name, action.payload.get('effect_code')])
                    if evade and len(windows) == 1:
                        board.perform_action(dict(type='chain_react', unit_id=target.unit_id, action_code='evasion',
                                                  x=9, y=4))
                        continue
                board.perform_action({'type': 'chain_skip'})
            status = target.get_status('电闪雷鸣封锁')
            return dict(windows=windows, duration=status.duration if status else None,
                        landing=target.position.to_dict(), mana=target.current_mana, hp=target.current_hp,
                        spent=kamp.get_skill('kamp_thunder_seal').uses_this_turn)

        skipped, evaded = replay(False), replay(True)
        self.outcome(skip=skipped, actual_evasion=evaded)
        self.assertEqual(len(skipped['windows']), 1)
        self.assertEqual(len(evaded['windows']), 1)
        self.assertEqual((skipped['duration'], skipped['hp'], skipped['spent']), (3, 16, 1))
        self.assertEqual((evaded['duration'], evaded['hp'], evaded['spent'], evaded['mana']), (None, 16, 1, 0.5))

