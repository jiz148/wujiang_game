"""Prove Cat's ordinary defensive skill durations through public turns."""
from hero_audit_cat_traits import CatTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class CatDefenseAudit(CatTraitsAudit):
    def harden_lifecycle(self):
        battle, cat, _ = self.threat_board(cat_starts=True)
        guard, mana = cat.stat('defense'), cat.current_mana
        cast = dict(type='skill', unit_id=cat.unit_id, skill_code='harden')
        battle.perform_action(cast)
        self.assertEqual((cat.stat('defense'), cat.current_mana), (guard + 1, mana - 1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(cast)
        self.assertEqual((cat.stat('defense'), cat.current_mana), (guard + 1, mana - 1))
        for own_turn in (1, 2):
            battle.perform_action(dict(type='end_turn'))
            for _ in range(len(battle.turn_order_unit_ids)):
                if battle.active_turn_unit_id == cat.unit_id:
                    break
                battle.perform_action(dict(type='end_turn'))
            self.assertEqual(battle.active_turn_unit_id, cat.unit_id)
            if own_turn == 1:
                self.assertEqual(cat.stat('defense'), guard + 1)
                self.assertFalse(cat.get_skill('harden').can_use(battle, cat)[0])
        self.assertEqual(cat.stat('defense'), guard)
        self.assertTrue(cat.get_skill('harden').can_use(battle, cat)[0])

    def knockback_blocked_and_free(self):
        battle, cat, foe = self.threat_board(cat_starts=False)
        pushed, obstructed, obstacle = [create_hero('elite_soldier', 2) for _ in range(3)]
        battle.add_unit(pushed, core.Position(4, 3))
        battle.add_unit(obstructed, core.Position(4, 5))
        battle.add_unit(obstacle, core.Position(4, 6))
        mana = cat.current_mana
        battle.perform_action(dict(type='skill', unit_id=foe.unit_id, skill_code='pierce',
                                   cells=[dict(x=3, y=4), dict(x=4, y=4)]))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        reaction = cat.get_skill('knockback')
        self.assertEqual(reaction.chain_speed, 2)
        self.assertTrue(reaction.can_react_to(battle, cat, chain.queued_action)[0])
        battle.perform_action(dict(type='chain_react', unit_id=cat.unit_id, action_code='knockback'))
        self.settle(battle)
        self.assertEqual(cat.current_mana, mana - 1)
        self.assertEqual(cat.total_shields(), 1)
        self.assertEqual(pushed.position, core.Position(4, 2))
        self.assertEqual(obstructed.position, core.Position(4, 5))
        battle.perform_action(dict(type='end_turn'))
        self.assertEqual(cat.total_shields(), 0)
