"""Resolve the declared black hole against shields and magic immunity."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core
from wujiang.tools.ai_stress import atomic_json


class GoldHoleDefenses(GoldHornAudit):
    def window_recipients_and_later_field(self):
        battle, gold, _, hisoka, enters = self.revived_board(with_window=True)
        hisoka.shields = enters.shields = 2
        battle.perform_action(dict(type='skill', unit_id=gold.unit_id, skill_code='hell_gold_hole'))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), hisoka.unit_id)
        self.assertIn(hisoka.unit_id, chain.queued_action.target_unit_ids)
        self.assertNotIn(enters.unit_id, chain.queued_action.target_unit_ids)
        battle.move_unit(enters, core.Position(11, 7), forced=True, via_skill=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=12, y=6))
        self.settle(battle)
        self.assertEqual((hisoka.total_shields(), enters.total_shields()), (2, 2))
        self.assertFalse(hisoka.cannot_move or enters.cannot_move)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, enters)
        self.assertTrue(enters.cannot_move)
        self.assertEqual(enters.position, core.Position(9, 6))
        self.assertEqual(hisoka.position, core.Position(12, 6))

    def shield_removed_magic_immunity_stays(self):
        battle, gold, _, covered, immune = self.revived_board()
        battle.move_unit(immune, core.Position(10, 7), forced=True, via_skill=True)
        covered.shields = immune.shields = 2
        immune.magic_immunity = True
        skill = gold.get_skill('hell_gold_hole')
        battle.perform_action(dict(type='skill', unit_id=gold.unit_id, skill_code=skill.code))
        self.settle(battle)
        recorded = dict(shielded_hp=covered.current_hp, shielded_shields=covered.total_shields(),
                        shielded_cannot_move=covered.cannot_move, immune_hp=immune.current_hp,
                        immune_shields=immune.total_shields(), immune_cannot_move=immune.cannot_move)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, immune)
        recorded['immune_position'] = immune.position.to_dict()
        atomic_json(Path('outcome.json'), recorded)
        self.assertEqual((recorded['shielded_hp'], recorded['shielded_shields'], recorded['shielded_cannot_move']),
                         (16, 1, True))
        self.assertEqual((recorded['immune_hp'], recorded['immune_shields'], recorded['immune_cannot_move']),
                         (16, 2, False))
        self.assertEqual(immune.position, core.Position(10, 7))
