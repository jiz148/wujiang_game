"""R160 untouched thirty-unit turn for whole standard AI timing."""

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.heroes.registry import create_hero


class DeadSoulOpportunity(GreatGodChoices):
    def full_turn_opportunities(self):
        actor = create_hero('excel_r160', 1)
        foe, reservoir, line_end = (create_hero('elite_soldier', 2) for _ in range(3))
        battle = self.make_board([(actor, 5, 5), (foe, 6, 5), (reservoir, 7, 5),
                                 (line_end, 8, 5)], (actor, foe, reservoir, line_end))
        actor.current_mana = 3
        foe.current_hp = 0.5
        reservoir.current_mana = 1
        self.assertEqual(set(actor.skill_map()), {'shensu', 'fly_leap', 'drain_mana', 'protection',
                         'machine_gun', 'spirit_axe', 'forbidden_magus_sin', 'hungry_soul_rewind'})
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((actor.attacks_used, actor.normal_move_actions_used), (0, 0))
        self.assertFalse(actor.get_skill('forbidden_magus_sin').can_use(battle, actor)[0])
        self.save_board(battle, actor, '30单位完整进攻轮，正面有近敌、两格有魔目标及可实际选的三格机枪线，左侧空位可移动')
