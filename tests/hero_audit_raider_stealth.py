"""Separate a legitimate stealth opportunity from the AI's tactical decision."""

from pathlib import Path

from hero_audit_raider_shared import RaiderShared
from wujiang.tools.ai_stress import atomic_json


class RaiderStealthAudit(RaiderShared):
    def fatal_visible_baseline(self):
        battle, raider, enemy = self.common_board(enemy_first=False)
        raider.current_hp, raider.current_mana = 0.125, 3
        enemy.base_stats.attack = 10
        battle.perform_action(dict(type='move', unit_id=raider.unit_id, x=4, y=4))
        self.settle(battle)
        self.assertIn(raider.unit_id, battle.basic_attack_target_ids_for_payload(enemy))
        self.save_board(battle, raider, '已移动的突袭者只有0.125血，邻近敌方下一次正式普攻足以击破')
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=raider.unit_id))
        self.settle(battle)
        self.assertFalse(raider.alive)

        restored = self.restore()
        actor, opponent = restored.get_unit(raider.unit_id), restored.get_unit(enemy.unit_id)
        payload = dict(type='skill', unit_id=raider.unit_id, skill_code='stealth')
        self.hide(restored, actor, opponent, payload)
    def chooses_to_survive(self):
        self.fatal_visible_baseline()
        battle = self.restore()
        choice = self.free_action(battle)
        record = dict(no_stealth_killed=True, manual_survived=True, standard=choice)
        atomic_json(Path('outcome.json'), record)
        self.assertEqual(choice.get('skill_code'), 'stealth')
        battle.perform_action(choice)
        self.settle(battle)
        self.assertTrue(battle.get_unit(choice['unit_id']).is_stealthed())

    def holds_when_unthreatened(self):
        battle, raider, enemy = self.common_board(enemy_first=False)
        raider.current_hp, raider.current_mana = 0.125, 3
        enemy.base_stats.attack = 10
        battle.move_unit(enemy, enemy.position.offset(5, 0), via_skill=True, allow_anywhere=True)
        battle.perform_action(dict(type='move', unit_id=raider.unit_id, x=4, y=4))
        self.settle(battle)
        self.assertNotIn(raider.unit_id, battle.basic_attack_target_ids_for_payload(enemy))
        self.save_board(battle, raider, '敌方下一位武将的正式普攻无法覆盖，突袭者已移动')
        chosen = self.free_action(battle)
        atomic_json(Path('outcome.json'), dict(standard=chosen, mana_before=3))
        self.assertNotEqual(chosen.get('skill_code'), 'stealth')
        battle.perform_action(chosen)
        self.settle(battle)
        self.assertEqual(raider.current_mana, 3)
        self.assertFalse(raider.is_stealthed())
