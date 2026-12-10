"""Focused R207 evasion, absorption immunity, and ordinary attack follow-ups."""

from hero_audit_kamp_native_edges import KampNativeEdges
from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.common import is_mana_drain_immune
from wujiang.tactical.heroes.registry import create_hero


class KampNativeFollowups(KampNativeEdges):
    def first_link_cannot_follow_an_actual_evasion_or_continue_from_an_empty_tile(self):
        kamp, witness, evader, last = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('bard', 1), ('excel_r162', 2), ('bard', 2)))
        board = self.arena([(kamp, (3, 5)), (witness, (3, 4)), (evader, (6, 5)), (last, (8, 5))],
                           (kamp, evader, last, witness))
        self.healthy((kamp, witness, evader, last))
        kamp.current_mana, evader.current_mana, last.current_mana = 1, 1, 3
        board.perform_action(self.chain(kamp, evader, last))
        pending = board.pending_chain
        self.assertIsNotNone(pending)
        self.assertEqual(pending.current_unit_id(), evader.unit_id)
        self.assertEqual(pending.queued_action.target_unit_ids, [evader.unit_id])
        self.assertIn('evasion', {option.action_code for option in pending.options_by_unit[evader.unit_id]})
        self.play(board, dict(type='chain_react', unit_id=evader.unit_id, action_code='evasion', x=7, y=5))
        self.assertEqual(evader.position, Position(7, 5))
        damage = [unit.current_hp for unit in (evader, last, witness)]
        mana = [unit.current_mana for unit in (evader, last, kamp)]
        self.outcome(old_cell=dict(x=6, y=5), evasion=evader.position.to_dict(), hp=damage, mana=mana)
        self.assertEqual(damage, [16, 16, 15])
        self.assertEqual(mana, [0.5, 3, 0])

    def a_mana_drain_immune_link_takes_damage_and_can_still_conduct(self):
        kamp, immune, latter = (create_hero(code, side) for code, side in (
            ('excel_r207', 1), ('excel_r025', 2), ('bard', 2)))
        board = self.arena([(kamp, (3, 5)), (immune, (6, 5)), (latter, (8, 5))], (kamp, immune, latter))
        self.healthy((kamp, immune, latter))
        kamp.current_mana, immune.current_mana, latter.current_mana = 1, 3, 3
        self.assertTrue(is_mana_drain_immune(immune))
        self.assertFalse(immune.magic_immunity)
        self.play(board, self.chain(kamp, immune, latter))
        hp = [unit.current_hp for unit in (immune, latter)]
        mana = [unit.current_mana for unit in (immune, latter, kamp)]
        self.outcome(innate_drain_immunity=True, both_damage_received=hp, final_mana=mana)
        self.assertEqual(hp, [7, 8])
        self.assertEqual(mana, [3, 1, 2])

    def nearby_basic_hits_twice_on_either_side_and_each_declaration_has_one_aftershock(self):
        def replay(side, distance):
            kamp, victim, witness, reserve = (create_hero(code, player) for code, player in (
                ('excel_r207', 1), ('bard', side), ('bard', 1), ('bard', 2)))
            board = self.arena([(kamp, (3, 5)), (victim, (3+distance, 5)),
                                (witness, (3, 4)), (reserve, (12, 8))],
                               (kamp, victim, witness, reserve))
            self.healthy((kamp, victim, witness, reserve))
            self.play(board, self.strike(kamp, victim))
            result = (victim.current_hp, witness.current_hp, kamp.attacks_used, reserve.current_hp)
            return result

        enemy_near = replay(2, 1)
        friend_near = replay(1, 1)
        enemy_far = replay(2, 2)
        self.outcome(enemy_near=enemy_near, friend_near=friend_near, enemy_far=enemy_far)
        self.assertEqual(enemy_near, (13, 15, 1, 16))
        self.assertEqual(friend_near, (13, 15, 1, 16))
        self.assertEqual(enemy_far, (14, 15, 1, 16))

