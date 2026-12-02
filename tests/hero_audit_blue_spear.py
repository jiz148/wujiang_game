"""R041's own-turn fee waiver applies once across different registered skills."""
from hero_audit_opportunities import DirectedBattle


class FirstFree(DirectedBattle):
    def haste_and_harden(self):
        battle, actor, _ = self.duel()
        action = dict(type='skill', unit_id=actor.unit_id)
        mana, start, distance = actor.current_mana, actor.position, actor.normal_move_distance()
        battle.perform_action(action | dict(skill_code='shensu'))
        self.assertEqual(actor.current_mana, mana)
        self.assertEqual(actor.position, start)
        self.assertEqual(actor.normal_move_distance(), distance + 3)
        self.assertFalse(actor.get_skill('shensu').can_use(battle, actor)[0])
        guard = actor.stat('defense')
        battle.perform_action(action | dict(skill_code='harden'))
        self.assertEqual(actor.current_mana, mana - 1)
        self.assertEqual(actor.stat('defense'), guard + 1)
        landing = next(p for p in battle.reachable_positions(actor, max_distance=actor.normal_move_distance(),
                       use_movement_cost=True) if p != start and battle.can_place_unit(actor, p))
        battle.perform_action(dict(type='move', unit_id=actor.unit_id, **landing.to_dict()))
        self.assertEqual(actor.position, landing)
        self.assertFalse(actor.has_status('神速'))
        battle.perform_action({'type': 'end_turn'})
        battle.perform_action({'type': 'end_turn'})
        self.assertIs(battle.current_turn_unit(), actor)
        mana = actor.current_mana
        battle.perform_action(action | dict(skill_code='shensu'))
        self.assertEqual(actor.current_mana, mana)
