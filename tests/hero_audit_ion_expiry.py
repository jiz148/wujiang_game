"""Leave a genuine temporary shield unused by displacing its recipient before the declared area hits."""
from unittest.mock import patch

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core


class Expiry(Factory):
    def displaced(self):
        battle, actor, ally, attacker = self.board(reacting=True)
        battle.configure_turn_order([attacker.unit_id, actor.unit_id, *(u.unit_id for u in battle.all_units()
                                                                      if u not in (actor, attacker))])
        battle.start_battle()
        actor.base_stats.defense = ally.base_stats.defense = 1
        hp = (actor.current_hp, ally.current_hp)
        battle.perform_action(dict(type='skill', unit_id=attacker.unit_id, skill_code='pierce',
                                   cells=[core.Position(x, 2).to_dict() for x in (3, 4)]))
        for _ in range(64):
            if not battle.pending_chain or battle.pending_chain.current_unit_id() == actor.unit_id:
                break
            battle.perform_action(dict(type='chain_skip'))
        shield = actor.get_skill('ion_shield')
        granted, left = [], []
        apply, expire = shield.apply_shields, battle.expire_chain_temporary_statuses

        def grant_then_move(*args):
            apply(*args)
            granted.append((actor.temporary_shields, ally.temporary_shields))
            battle.move_unit(ally, core.Position(3, 3), via_skill=True, forced=True, triggered_by_reaction=True)

        def record_expiry():
            left.append((actor.temporary_shields, ally.temporary_shields))
            expire()

        with patch.object(shield, 'apply_shields', side_effect=grant_then_move), \
                patch.object(battle, 'expire_chain_temporary_statuses', side_effect=record_expiry):
            battle.perform_action(dict(type='chain_react', unit_id=actor.unit_id, action_code=shield.code,
                                       target_unit_ids=[actor.unit_id, ally.unit_id]))
            self.settle(battle)
        self.assertEqual(granted, [(1, 1)])
        self.assertIn((0, 1), left)
        self.assertEqual(ally.position, core.Position(3, 3))
        self.assertEqual((actor.current_hp, ally.current_hp), hp)
        self.assertEqual((actor.temporary_shields, ally.temporary_shields), (0, 0))
