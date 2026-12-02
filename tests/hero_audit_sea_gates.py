"""R176's extra use still obeys the ordinary action gates."""

from pathlib import Path

from hero_audit_sea_entitlement import SeaEntitlementAudit
from wujiang.tactical.engine import core
from wujiang.tools.ai_stress import atomic_json


class SeaFreeGates(SeaEntitlementAudit):
    def the_free_slot_cannot_bypass_skill_ban_cooldown_or_spent_ultimate(self):
        board, actor, first, second, _ = self.set_up_free_wave()
        wave = actor.get_skill(self.wave)
        cast = self.wave_at(board, actor, first, second)
        before = (actor.current_mana, first.current_hp, second.current_hp)
        self.assertEqual(wave.mana_cost_for_payload(board, actor, cast), 0)
        actor.cannot_use_skills = True
        with self.assertRaises(core.ActionError):
            board.perform_action(cast)
        actor.cannot_use_skills = False
        wave.cooldown_remaining = 1
        with self.assertRaises(core.ActionError):
            board.perform_action(cast)
        wave.cooldown_remaining = 0
        bomb = actor.get_skill("water_dragon_bomb")
        self.assertEqual(bomb.uses_this_battle, 1)
        cells = [cell.to_dict() for cell in bomb.patterns(board, actor)[0]]
        with self.assertRaises(core.ActionError):
            board.perform_action(self.skill(actor, bomb.code, cells=cells))
        self.assertEqual((actor.current_mana, first.current_hp, second.current_hp), before)
        self.assertEqual((wave.uses_this_turn, wave.mana_cost_for_payload(board, actor, cast)), (0, 0))
        self.play(board, cast)
        self.assertEqual((actor.current_mana, wave.uses_this_turn, wave.uses_this_battle), (before[0], 0, 1))
        atomic_json(Path("outcome.json"), dict(skill_ban=True, cooldown=True,
                    bomb_uses=bomb.uses_this_battle, free_cast_kept=True))
