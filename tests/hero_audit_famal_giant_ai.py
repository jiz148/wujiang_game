"""A real attack made possible by opting into Famal's giant form."""

from hero_audit_famal_common import FamalCommonAudit
from wujiang.tactical.heroes.registry import create_hero


class FamalGiantAIAudit(FamalCommonAudit):
    def giant_opens_attack_against_an_enemy_at_five(self):
        actor, enemy = create_hero('excel_r163', 1), create_hero('elite_soldier', 2)
        battle = self.ready_board(actor, [(actor, 5, 5), (enemy, 10, 5)], (actor, enemy))
        actor.current_mana, actor.cannot_move = 3, True
        enemy.magic_immunity, enemy.current_mana, enemy.current_hp = True, 0, 0.25
        self.assertFalse(battle.unit_target_in_range_and_line(actor, enemy, actor.targeting_range()))
        self.assertTrue(actor.has_flying)
        control = self.skill(actor, 'famal_giant_form')

        def play(board, action):
            source, target = board.get_unit(actor.unit_id), board.get_unit(enemy.unit_id)
            self.play(board, action)
            self.assertEqual((source.current_mana, source.targeting_range(), source.has_flying), (2, 5, False))
            self.assertTrue(board.unit_target_in_range_and_line(source, target, source.targeting_range()))
            self.play(board, dict(type='attack', unit_id=source.unit_id, target_unit_id=target.unit_id))
            self.assertNotIn(target.unit_id, board.units)
            return dict(mana=source.current_mana, range=source.targeting_range(), defeated=target.unit_id)

        self.compare(battle, actor, '不能移动，邻近五格有残血魔免敌方，开巨大化才能在原格普攻击破', control, play)
