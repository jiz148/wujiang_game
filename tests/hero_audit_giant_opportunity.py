"""Prepare a live 30-unit R154 turn with competing tactical options."""

from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.heroes.registry import create_hero


class GiantOpportunity(GreatGodAudit):
    def competing_actions(self):
        giant = create_hero('excel_r154', 1)
        ally = create_hero('excel_r190', 1)
        near = create_hero('bard', 2)
        far = create_hero('elite_soldier', 2)
        battle = self.make_board([(giant, 5, 5), (ally, 5, 7), (near, 7, 5), (far, 8, 4)],
                                 (giant, near, ally, far))
        ally.current_hp = 0.5
        ally.current_mana = 0
        giant.current_mana = 1
        near.current_hp = 0.5
        self.assertIs(battle.current_turn_unit(), giant)
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)
        for code in ('harden', 'giant_guard_roar', 'giant_remote_breath', 'giant_regeneration'):
            self.assertTrue(giant.get_skill(code).can_use(battle, giant)[0], code)
        self.save_board(battle, giant, '完整本人轮，范内可进攻，近邻飞龙缺血魔，四项主动均有使用机会')
