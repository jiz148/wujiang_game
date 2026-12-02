"""Control cases for actions retained under the gold black hole."""

from hero_audit_gold_horn import GoldHornAudit
from wujiang.tactical.engine import core


class GoldHoleActions(GoldHornAudit):
    def active_skill_rejected_basic_attack_works(self):
        battle, gold, _, covered, _ = self.revived_board()
        battle.move_unit(covered, core.Position(8, 6), via_skill=True, forced=True, max_distance=3)
        battle.perform_action(dict(type='skill', unit_id=gold.unit_id, skill_code='hell_gold_hole'))
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, covered)
        self.assertEqual(covered.position, core.Position(7, 6))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='skill', unit_id=covered.unit_id, skill_code='pierce',
                                       cells=[{'x': 6, 'y': 6}, {'x': 5, 'y': 6}]))
        before = gold.current_hp
        battle.perform_action(dict(type='attack', unit_id=covered.unit_id, target_unit_id=gold.unit_id))
        self.settle(battle)
        self.assertEqual(covered.attacks_used, 1)
        self.assertLess(gold.current_hp, before)

    def reaction_works_while_field_is_active(self):
        battle, gold, _, covered, _ = self.revived_board()
        battle.move_unit(covered, core.Position(7, 6), via_skill=True, forced=True, max_distance=4)
        battle.perform_action(dict(type='skill', unit_id=gold.unit_id, skill_code='hell_gold_hole'))
        self.settle(battle)
        self.assertTrue(covered.cannot_move)
        mana, hp = covered.current_mana, covered.current_hp
        battle.perform_action(dict(type='attack', unit_id=gold.unit_id, target_unit_id=covered.unit_id))
        self.assertEqual(battle.pending_chain.current_unit_id(), covered.unit_id)
        battle.perform_action(dict(type='chain_react', unit_id=covered.unit_id, action_code='protection'))
        self.settle(battle)
        self.assertEqual((covered.current_mana, covered.current_hp), (mana - 1, hp))
        self.assertTrue(covered.cannot_move)
