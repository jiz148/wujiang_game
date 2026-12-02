"""A replayable wavelength board with a production stat modifier."""

from hero_audit_miracle_choices import MiracleChoices
from wujiang.tactical.heroes.common import StatModifierStatus


class WavelengthTiming(MiracleChoices):
    def prepare(self):
        battle, mage, enemy, _ = self.board(enemy_code='excel_r145')
        enemy.max_health = enemy.current_hp = 16
        enemy.base_stats.attack, enemy.base_stats.defense = 8, 6
        enemy.base_stats.speed, enemy.base_stats.attack_range = 2, 3
        enemy.shields = 2
        battle.perform_action(dict(type='attack', unit_id=mage.unit_id, target_unit_id=enemy.unit_id))
        self.settle(battle)
        self.assertEqual((mage.attacks_used, enemy.total_shields()), (1, 1))
        enemy.add_status(StatModifierStatus('定向临时攻击', attack_delta=2, duration=1), source=enemy)
        self.assertEqual(enemy.stat('attack'), 10)
        self.save_board(battle, mage, '三十单位，正式普攻后敌将有效攻10、范3且还持有一层盾，采用可独立回放的正式加攻状态')
        cast = dict(type='skill', unit_id=mage.unit_id, skill_code='wavelength_conversion',
                    option_code='attack:attack_range', target_unit_id=enemy.unit_id)
        self.play_wavelength(battle, mage, enemy, cast)
