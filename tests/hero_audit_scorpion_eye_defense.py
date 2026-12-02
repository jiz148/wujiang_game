"""R174 interaction with the real R028 piercing defense."""

from pathlib import Path

from hero_audit_scorpion_eye import ScorpionEyeAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ScorpionEyeDefenseAudit(ScorpionEyeAudit):
    def eye_respects_fei_wang_pierce_immunity(self):
        def cast(starting_shields):
            scorpion = create_hero('excel_r174', 1)
            victim = create_hero('excel_r028', 2)
            battle = self.make_board([(scorpion, 5, 5), (victim, 6, 5)], (scorpion, victim))
            scorpion.current_mana = victim.current_mana = 0
            victim.base_stats.speed = 5
            victim.shields = starting_shields
            result = dict(shields_before=victim.total_shields(), life_before=victim.current_hp,
                          position_before=victim.position.to_dict(), speed_before=victim.stat('speed'),
                          pierce_immunity=any(part.ignores_incoming_piercing for part in victim.iter_components()))
            action = self.eye(scorpion, victim)
            battle.perform_action(action)
            while battle.pending_damage_choice is None and battle.pending_chain is not None:
                battle.perform_action({'type': 'chain_skip'})
            prompt = battle.pending_damage_choice
            result.update(cast=action, prompt=prompt is not None, owner=prompt['unit_id'] if prompt else None,
                          options=prompt['options'] if prompt else [])
            if prompt is not None:
                self.play(battle, self.choice(victim, 'slow'))
            result.update(shields_after=victim.total_shields(), life_after=victim.current_hp,
                          position_after=victim.position.to_dict(), speed_after=victim.stat('speed'),
                          slowed=victim.has_status(self.slow_name))
            return result

        shielded, unshielded = cast(1), cast(0)
        atomic_json(Path('outcome.json'), dict(shielded=shielded, unshielded=unshielded))
        for outcome in (shielded, unshielded):
            self.assertTrue(outcome['pierce_immunity'])
            self.assertEqual(outcome['life_after'], outcome['life_before'])
            self.assertEqual(outcome['position_after'], outcome['position_before'])
            self.assertEqual(outcome['shields_after'], 0)
        self.assertFalse(shielded['prompt'])
        self.assertFalse(shielded['slowed'])
        self.assertEqual(shielded['speed_after'], shielded['speed_before'])
        self.assertTrue(unshielded['prompt'])
        self.assertEqual(unshielded['owner'], unshielded['cast']['target_unit_id'])
        self.assertEqual(unshielded['options'], ['move', 'slow'])
        self.assertTrue(unshielded['slowed'])
        self.assertEqual(unshielded['speed_after'], 2)
