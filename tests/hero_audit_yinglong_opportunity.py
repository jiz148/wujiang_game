"""A full standard decision from an untouched 30-unit Yinglong turn."""

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.heroes.registry import create_hero


class YinglongOpportunity(GreatGodAudit):
    def full_turn(self):
        actor = create_hero('excel_r161', 1)
        east, south, edge = (create_hero('elite_soldier', 2) for _ in range(3))
        ally = create_hero('bard', 1)
        battle = self.make_board([(actor, 5, 5), (east, 7, 5), (south, 5, 7),
                                 (edge, 8, 8), (ally, 4, 6)], (actor, east, south, edge, ally))
        east.current_hp = 0.5
        east.current_mana = south.current_mana = 1
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((actor.attacks_used, actor.normal_move_actions_used), (0, 0))
        self.assertEqual(set(actor.skill_map()), {'shensu', 'split', 'remote_dragon_breath',
                         'yinglong_rage', 'knockback', 'yinglong_scale_noise'})
        self.save_board(battle, actor, '30单位开局，东西和南向有敌，另有空落点和近处友军，保留双线、暴怒、免费龙息、噪音及移动的合法竞争')
