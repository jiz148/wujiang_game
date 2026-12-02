"""SEM-R186-01 on a real handoff during the recipient's own turn."""

from pathlib import Path

from hero_audit_opossum_handoff import OpossumHandoffAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class OpossumAnsweredAudit(OpossumHandoffAudit):
    def recipient_can_spend_the_handoff_until_its_next_turn_ends(self):
        observations = {}
        for branch in ('current_turn', 'next_turn', 'expires'):
            with self.subTest(branch=branch):
                receiver, opossum, foe = (create_hero(code, side) for code, side in
                                           (('excel_r191', 1), ('excel_r186', 1), ('bard', 2)))
                pieces = [(receiver, 3, 5), (opossum, 4, 5), (foe, 4, 3)]
                pieces += [(create_hero('elite_soldier', 2), 1 + i % 13, 12 + i // 13)
                           for i in range(30 - len(pieces))]
                board = self.make_board(pieces, (receiver, foe, opossum))
                self.assertIs(board.current_turn_unit(), receiver)
                receiver.base_stats.attack, receiver.current_mana = 6, 1.5
                opossum.current_hp, opossum.current_mana, opossum.shields = 0.25, 0, 0
                foe.max_health = foe.current_hp = 6
                foe.current_mana, foe.shields, foe.base_stats.defense = 0, 0, 5
                kill = self.skill(receiver, 'pierce', cells=[dict(x=x, y=5) for x in (4, 5)])
                board.perform_action(kill)
                active = self.open_smile_prompt(board)
                self.assertEqual(active['choice_context']['opossum_smile_step'], 'activate')
                board.perform_action(self.choice(opossum, 'use'))
                explode = self.open_smile_prompt(board)
                self.assertEqual(explode['choice_context']['opossum_smile_step'], 'explode')
                board.perform_action(self.choice(opossum, 'decline'))
                handoff = self.open_smile_prompt(board)
                self.assertEqual((handoff['choice_context']['opossum_smile_step'], handoff['options']),
                                 ('handoff', [receiver.unit_id]))
                self.play(board, self.choice(opossum, receiver.unit_id))
                self.assertNotIn(opossum.unit_id, board.units)
                self.assertEqual((receiver.position, receiver.current_mana, receiver.has_status(self.boost)),
                                 (core.Position(4, 5), 0, True))
                self.assertIs(board.current_turn_unit(), receiver)

                followup = self.skill(receiver, 'pierce', cells=[dict(x=4, y=y) for y in (4, 3)])
                if branch != 'current_turn':
                    self.play(board, {'type': 'end_turn'})
                    observations[branch] = {'after_grant_turn': receiver.has_status(self.boost)}
                    atomic_json(Path('outcome.json'), observations)
                    self.assertTrue(receiver.has_status(self.boost))
                    self.arrive(board, receiver)
                    self.assertTrue(receiver.has_status(self.boost))
                if branch == 'expires':
                    self.play(board, {'type': 'end_turn'})
                    self.assertFalse(receiver.has_status(self.boost))
                    self.arrive(board, receiver)
                    hp = foe.current_hp
                    with self.assertRaises(core.ActionError):
                        board.perform_action(followup)
                    self.assertEqual((receiver.current_mana, foe.current_hp), (0, hp))
                    observations[branch]['expired_and_rejected'] = True
                else:
                    before = foe.current_hp
                    normal_uses = receiver.get_skill('pierce').uses_this_turn
                    self.play(board, followup)
                    self.assertLess(foe.current_hp, before)
                    self.assertEqual((receiver.current_mana, receiver.has_status(self.boost)), (0, False))
                    self.assertEqual(receiver.get_skill('pierce').uses_this_turn, normal_uses)
                    with self.assertRaises(core.ActionError):
                        board.perform_action(followup)
                    observations[branch] = dict(before=before, hp=foe.current_hp, normal_uses=normal_uses)
                atomic_json(Path('outcome.json'), observations)
