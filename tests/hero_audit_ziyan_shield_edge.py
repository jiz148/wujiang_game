"""Distinguish a lethal-damage shield from immunity to non-damage skills."""

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero


class ZiyanShieldEdge(MirrorCommonAudit):
    def the_conspiracy_shield_does_not_stop_real_chain_pull(self):
        actor, enemy = create_hero('excel_r177', 1), create_hero('li', 2)
        board = Battle(width=12, height=12)
        board.add_unit(actor, Position(5, 5))
        board.add_unit(enemy, Position(9, 5))
        board.configure_turn_order([actor.unit_id, enemy.unit_id])
        board.start_battle()
        actor.current_hp, actor.current_mana, enemy.current_mana = .5, 0, .5
        self.play(board, self.skill(actor, 'red_lion_change'))
        self.play(board, self.skill(actor, 'conspiracy_shield'))
        self.assertTrue(actor.has_status('阴谋之盾'))
        self.advance(board, enemy)
        cast = self.skill(enemy, 'chain_pull', cells=[Position(x, 5).to_dict() for x in range(8, 3, -1)])
        self.assertEqual(board.build_queued_action(cast).target_unit_ids, [actor.unit_id])
        self.play(board, cast)
        self.assertEqual((actor.position, actor.current_hp, actor.has_status('阴谋之盾'), enemy.current_mana),
                         (Position(8, 5), .5, True, 0))
