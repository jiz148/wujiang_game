"""An unrestricted opening turn for Hisoka's full standard choice."""
from hero_audit_great_god import GreatGodAudit
from wujiang.tactical.heroes.registry import create_hero


class HisokaOpportunity(GreatGodAudit):
    def competing_actions(self):
        actor, ally, near, diagonal, remote = (create_hero(code, side) for code, side in (
            ('excel_r156', 1), ('bard', 1), ('bard', 2), ('excel_r151', 2), ('elite_soldier', 2)))
        battle = self.make_board([(actor, 5, 5), (ally, 5, 7), (near, 7, 5),
                                  (diagonal, 8, 8), (remote, 10, 5)],
                                 (actor, ally, near, diagonal, remote))
        near.current_hp = 0.75
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertIsNone(battle.pending_chain)
        self.assertIsNone(battle.pending_damage_choice)
        active = {'hisoka_stick', 'hisoka_poker_bomb', 'hisoka_thread', 'hisoka_naraka', 'hisoka_circus_mirage'}
        self.assertLessEqual(active, {entry['code'] for entry in battle.action_snapshot_for(actor)['actions']})
        self.save_board(battle, actor, '五项专属主动同时可用，敌我30单位在场，西索本人的正式行动轮')
