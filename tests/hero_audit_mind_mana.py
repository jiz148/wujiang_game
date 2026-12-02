"""R152's printed starting mana and its distinct recovery cap."""

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.heroes.registry import create_hero


class MindMana(GoldHornAudit):
    def initial_mana_and_first_recovery(self):
        actor, enemy = create_hero('excel_r152', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 4, 4), (enemy, 10, 4)], (enemy, actor))
        self.assertIs(battle.current_turn_unit(), enemy)
        self.assertEqual((actor.current_mana, actor.max_mana()), (5, 9))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), actor)
        self.assertEqual((actor.current_mana, actor.max_mana()), (6, 9))
