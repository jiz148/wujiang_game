"""A live thirty-unit turn with the Rose's competing tactical options."""

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.heroes.registry import create_hero


class RoseOpportunity(GreatGodAudit):
    def competing_actions(self):
        rose = create_hero('excel_r155', 1)
        ally = create_hero('bard', 1)
        near = create_hero('bard', 2)
        far = create_hero('elite_soldier', 2)
        flank = create_hero('elite_soldier', 2)
        battle = self.make_board([(rose, 4, 4), (ally, 3, 5), (near, 5, 4), (far, 7, 4), (flank, 7, 5)],
                                 (rose, near, ally, far, flank))
        rose.current_mana = 3
        near.current_hp = 0.5
        self.assertIs(battle.current_turn_unit(), rose)
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)
        active = {'machine_gun', 'fly_leap', 'chain_pull', 'chainsaw_storm'}
        offered = {action['code'] for action in battle.action_snapshot_for(rose)['actions']}
        self.assertLessEqual(active, offered)
        self.save_board(battle, rose, '本体未施放风暴、未耗移动和攻击，近敌可打并有多种合法技能')
