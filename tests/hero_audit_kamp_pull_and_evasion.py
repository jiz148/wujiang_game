"""R207 native Chain Pull and Evasion through actual declarations and responses."""

from hero_audit_kamp_native_edges import KampNativeEdges
from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.registry import create_hero


class KampCommonPullAndEvasion(KampNativeEdges):
    def native_chain_pulls_only_the_first_unit_then_aftershock_hits_the_new_position(self):
        kamp, first, second, shielded, friend = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 2), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.arena([(kamp, (5, 5)), (first, (9, 5)), (second, (10, 5)),
                            (shielded, (5, 10)), (friend, (4, 6))],
                           (kamp, first, second, shielded, friend))
        self.healthy((kamp, first, second, shielded, friend))
        pull = kamp.get_skill('chain_pull')
        kamp.current_mana = 0
        line = [dict(x=x, y=5) for x in range(6, 11)]
        use = self.skill(kamp, 'chain_pull', cells=line)
        with self.assertRaises(ActionError):
            board.perform_action(use)
        self.assertEqual((kamp.current_mana, pull.uses_this_turn, first.position), (0, 0, Position(9, 5)))
        kamp.current_mana = 0.5
        with self.assertRaises(ActionError):
            board.perform_action(self.skill(kamp, 'chain_pull', cells=line[:-1]))
        self.assertEqual((kamp.current_mana, pull.uses_this_turn), (0.5, 0))
        self.assertEqual(board.build_queued_action(use).target_unit_ids, [first.unit_id])
        self.play(board, use)
        first_result = dict(position=first.position.to_dict(), source=kamp.position.to_dict(),
                            mana=kamp.current_mana, uses=pull.uses_this_turn,
                            hp=[unit.current_hp for unit in (first, second, friend)])
        self.assertEqual(first_result, dict(position=dict(x=6, y=5), source=dict(x=5, y=5),
                                           mana=0, uses=1, hp=[15, 16, 15]))
        kamp.current_mana = 0.5
        other_direction = self.skill(kamp, 'chain_pull', cells=[dict(x=5, y=y) for y in range(6, 11)])
        with self.assertRaises(ActionError):
            board.perform_action(other_direction)
        self.assertEqual((kamp.current_mana, pull.uses_this_turn), (0.5, 1))
        self.advance(board, kamp)
        self.assertEqual(pull.uses_this_turn, 0)
        shielded.shields = 1
        before = kamp.current_mana
        self.assertEqual(board.build_queued_action(other_direction).target_unit_ids, [shielded.unit_id])
        self.play(board, other_direction)
        shield_result = dict(position=shielded.position.to_dict(), shields=shielded.total_shields(),
                             hp=shielded.current_hp, fee=before-kamp.current_mana, uses=pull.uses_this_turn)
        self.outcome(first=first_result, shield_after_refresh=shield_result,
                     too_short_rejected=True, unaffordable_rejected=True, same_turn_rejected=True)
        self.assertEqual(shield_result, dict(position=dict(x=5, y=10), shields=0, hp=16, fee=0.5, uses=1))

    def native_evasion_rejects_illegal_landings_and_third_use_then_restores_at_the_edge(self):
        kamp, attacker, next_attacker, ally = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 2), ('bard', 2), ('bard', 1)))
        board = self.arena([(kamp, (2, 0)), (attacker, (6, 0)), (next_attacker, (0, 4)),
                            (ally, (3, 1))], (attacker, next_attacker, kamp, ally))
        self.healthy((kamp, attacker, next_attacker, ally))
        kamp.current_hp, kamp.current_mana, kamp.base_stats.defense = 4, 2, 3
        attacker.base_stats.attack, attacker.base_stats.attack_range = 4, 6
        attacker.base_attack_actions_per_turn = 3
        next_attacker.base_stats.attack, next_attacker.base_stats.attack_range = 4, 4
        board.blocked_cells.add((3, 0))
        evasion = kamp.get_skill('evasion')

        def begin(source):
            incoming = self.strike(source, kamp)
            board.perform_action(incoming)
            return {option['action_code']: option for option in board.reaction_snapshot_for(kamp)['actions']}

        def reply(x, y):
            return dict(type='chain_react', unit_id=kamp.unit_id, action_code='evasion', x=x, y=y)

        illegal = {}
        two_successes = []
        for index, x in enumerate((1, 0), start=1):
            offered = begin(attacker)
            self.assertEqual(offered['evasion']['chain_speed'], 2)
            if index == 1:
                for kind, bad in (('original', (2, 0)), ('occupied', (3, 1)), ('blocked', (3, 0)),
                                  ('too_far', (0, 0)), ('off_board', (2, -1))):
                    with self.assertRaises(ActionError) as rejected:
                        board.perform_action(reply(*bad))
                    illegal[kind] = str(rejected.exception)
                    self.assertEqual((kamp.position, kamp.current_mana, evasion.uses_this_turn),
                                     (Position(2, 0), 2, 0))
            self.play(board, reply(x, 0))
            paid = (kamp.position.to_dict(), kamp.current_hp, kamp.current_mana, evasion.uses_this_turn)
            self.assertEqual(paid, (dict(x=x, y=0), 4, 2-0.5*index, index))
            two_successes.append(paid)
        third = begin(attacker)
        self.assertNotIn('evasion', third)
        self.settle(board)
        self.assertEqual((kamp.position, kamp.current_hp, kamp.current_mana, evasion.uses_this_turn),
                         (Position(0, 0), 3, 1, 2))
        self.advance(board, next_attacker)
        self.assertIn('evasion', begin(next_attacker))
        self.play(board, reply(0, 1))
        final = (kamp.position.to_dict(), kamp.current_hp, kamp.current_mana, evasion.uses_this_turn)
        self.outcome(illegal_landings=illegal, two_paid_evasions=two_successes, third_unavailable=True,
                     third_original_cell_hp=3, later_corner_evasion=final)
        self.assertEqual(final, (dict(x=0, y=1), 3, 0.5, 1))


