"""Resolve half-piercing, magic immunity, and the victim's missed turn."""
from pathlib import Path

from hero_audit_silver_rebirth import SilverRebirth
from wujiang.tactical.engine import core
from wujiang.tools.ai_stress import atomic_json


class SilverDefenses(SilverRebirth):
    def guarded_hits_and_expiry(self):
        battle, actor, shielded, immune, _ = self.revived_board()
        shielded.base_stats.defense = 4
        shielded.shields = 1
        immune.shields = 1
        immune.magic_immunity = True
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='hell_silver_rock'))
        self.settle(battle)
        self.assertEqual((shielded.total_shields(), shielded.current_hp), (0, 9.75))
        self.assertEqual((immune.total_shields(), immune.current_hp), (1, 10))
        self.assertFalse(immune.has_status("Hell's Rock"))

        for _ in range(len(battle.turn_order_unit_ids)):
            if battle.active_turn_unit_id == shielded.unit_id:
                break
            self.assertTrue(shielded.has_status("Hell's Rock"))
            battle.perform_action(dict(type='end_turn'))
            self.settle(battle)
        self.assertEqual(battle.active_turn_unit_id, shielded.unit_id)
        self.assertTrue(shielded.has_status("Hell's Rock"))
        self.assertTrue(shielded.cannot_move and shielded.cannot_attack and shielded.cannot_use_skills)
        hp = actor.current_hp
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='attack', unit_id=shielded.unit_id, target_unit_id=actor.unit_id))
        self.assertEqual(actor.current_hp, hp)
        battle.perform_action(dict(type='end_turn'))
        self.assertFalse(shielded.has_status("Hell's Rock"))
        self.assertFalse(shielded.cannot_move or shielded.cannot_attack or shielded.cannot_use_skills)
        atomic_json(Path('silver-defenses.json'), dict(shielded_hp=shielded.current_hp, shielded_shields=0,
                                                      immune_hp=immune.current_hp, immune_shields=1,
                                                      next_attack_rejected=True, expired_on_owner_end=True))
