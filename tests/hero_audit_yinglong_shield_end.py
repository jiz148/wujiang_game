"""应龙震开剩余护盾随触发它的敌方回合结束而清除。"""

from pathlib import Path

from hero_audit_yinglong_special import YinglongSpecialAudit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class YinglongShieldEndAudit(YinglongSpecialAudit):
    def knockback_unused_shield_expires_at_the_attacking_enemys_turn_end(self):
        dragon = create_hero('excel_r161', 1)
        attacker = create_hero('dark_human', 2)
        support = create_hero('excel_r165', 1)
        battle = self.make_board([(dragon, 5, 5), (attacker, 8, 5), (support, 5, 8)], (dragon, attacker))
        dragon.max_health = dragon.current_hp = 8
        dragon.current_mana = 2
        attacker.base_stats.attack = 10
        attacker.base_stats.attack_range = 3
        support.current_mana = 1
        self.assertFalse(dragon.physical_immunity)
        toggle = self.skill(dragon, self.rage)
        self.play(battle, toggle)
        self.assertTrue(dragon.physical_immunity)
        self.advance(battle, attacker)
        attacking_turn = battle.turn_number
        self.assertEqual((dragon.current_hp, dragon.total_shields()), (8, 0))

        incoming = dict(type='attack', unit_id=attacker.unit_id, target_unit_id=dragon.unit_id)
        battle.perform_action(incoming)
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((dragon.current_hp, dragon.total_shields(), attacker.attacks_used), (8, 0, 1))
        self.assertTrue(any(dragon.name in line and '处于物免状态' in line for line in battle.logs))

        glove = self.skill(attacker, 'paralyzing_glove', target_unit_id=dragon.unit_id)
        expected_hp = 8 - battle.damage_rule.calculate_damage(4, dragon.stat('defense'))
        battle.perform_action(glove)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), dragon.unit_id)
        queued = battle.pending_chain.queued_action
        self.assertEqual((queued.action_type, queued.target_unit_ids), ('skill', [dragon.unit_id]))
        options = battle.reaction_snapshot_for(dragon)['actions']
        self.assertIn('knockback', {option['action_code'] for option in options})

        knockback = dict(type='chain_react', unit_id=dragon.unit_id, action_code='knockback')
        light_wall = dict(type='chain_react', unit_id=support.unit_id, action_code='light_wall',
                          target_unit_ids=[dragon.unit_id])
        battle.perform_action(knockback)
        self.assertEqual(battle.pending_chain.current_unit_id(), support.unit_id)
        self.play(battle, light_wall)
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)
        self.assertIs(battle.current_turn_unit(), attacker)
        self.assertEqual(battle.turn_number, attacking_turn)
        self.assertEqual(attacker.attacks_used, 1)
        self.assertTrue(dragon.has_status('麻痹'))
        self.assertEqual((support.current_mana, dragon.temporary_shields), (0, 0))
        self.assertEqual((dragon.alive, dragon.current_hp, dragon.current_mana,
                          dragon.get_skill('knockback').uses_this_battle, dragon.shields, dragon.total_shields()),
                         (True, expected_hp, 1, 1, 1, 1))
        residual = dict(turn=attacking_turn, active_unit=attacker.unit_id, hp=dragon.current_hp,
                        mana=dragon.current_mana, shields=dragon.total_shields(), paralyzed=dragon.has_status('麻痹'))

        end_turn = {'type': 'end_turn'}
        self.play(battle, end_turn)
        self.assertIs(battle.current_turn_unit(), dragon)
        self.assertGreater(battle.turn_number, attacking_turn)
        self.assertEqual((dragon.current_hp, dragon.physical_immunity, dragon.shields, dragon.total_shields()),
                         (expected_hp, True, 0, 0))
        atomic_json(Path('outcome.json'), dict(toggle=toggle, immune_attack=incoming, incoming_skill=glove,
                    reactions=[knockback, light_wall],
                    same_turn_after_chain=residual, end_turn=end_turn,
                    after_end_turn=dict(turn=battle.turn_number, active_unit=dragon.unit_id,
                                        hp=dragon.current_hp, shields=dragon.total_shields())))
