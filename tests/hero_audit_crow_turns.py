"""Crow Cut cooldown across actual turns and unrestricted response to an enemy passive."""
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots


class Crow(Factory):
    def cooldown(self):
        battle = core.Battle(width=10, height=10)
        crow, enemy = create_hero('excel_r074', 1), create_hero('elite_soldier', 2)
        battle.add_unit(crow, core.Position(1, 1))
        battle.add_unit(enemy, core.Position(6, 4))
        battle.configure_turn_order([enemy.unit_id, crow.unit_id])
        battle.start_battle()
        cut = crow.get_skill('crow_cut')
        for cooldown in (0, 2, 1, 0):
            self.assertIs(battle.current_turn_unit(), enemy)
            self.assertEqual(cut.cooldown_remaining, cooldown)
            origin = enemy.position
            dest = core.Position(7 if origin.x == 6 else 6, 4)
            battle.perform_action(dict(type='move', unit_id=enemy.unit_id, **dest.to_dict()))
            offered = False
            for _ in range(24):
                if battle.pending_chain is None:
                    break
                if battle.pending_chain.current_unit_id() == crow.unit_id:
                    options = battle.reaction_snapshot_for(crow)['actions']
                    offered = any(o['action_code'] == cut.code for o in options)
                    if offered:
                        battle.perform_action(dict(type='chain_react', unit_id=crow.unit_id, action_code=cut.code))
                        break
                battle.perform_action(dict(type='chain_skip'))
            self.settle(battle)
            self.assertEqual(offered, cooldown == 0)
            self.assertEqual(enemy.position, origin if offered else dest)
            battle.perform_action(dict(type='end_turn', unit_id=enemy.unit_id))
            self.assertIs(battle.current_turn_unit(), crow)
            battle.perform_action(dict(type='end_turn', unit_id=crow.unit_id))

    def passive_choice(self):
        battle = core.Battle(width=12, height=10)
        crow, fighter, enemy = create_hero('excel_r074', 1), create_hero('elite_soldier', 1), create_hero('li', 2)
        for u, pos in ((crow, (1,1)), (fighter, (3,3)), (enemy, (4,3))):
            battle.add_unit(u, core.Position(*pos))
        battle.configure_turn_order([fighter.unit_id, enemy.unit_id, crow.unit_id])
        battle.start_battle()
        battle.perform_action(dict(type='attack', unit_id=fighter.unit_id, target_unit_id=enemy.unit_id))
        self.advance_to(battle, enemy)
        battle.perform_action(dict(type='chain_react', unit_id=enemy.unit_id, action_code='protection'))
        self.advance_to(battle, crow)
        self.assertTrue(battle.pending_chain.passive_counter_phase)
        raw = snapshots.dumps(battle)
        ids = core._id_counter.peek(), base._unit_counter.peek()
        rng = random.getstate()
        outcomes = []
        for mode in ('skip', 'manual', 'standard'):
            battle = snapshots.loads(raw)
            actor, target = battle.get_unit(crow.unit_id), battle.get_unit(enemy.unit_id)
            random.setstate(rng)
            with core._id_counter._lock, base._unit_counter._lock:
                core._id_counter._next_value, base._unit_counter._next_value = ids
            options = battle.reaction_snapshot_for(actor)['actions']
            if mode == 'standard':
                action = ai.choose_chain_reaction(battle, actor, options, 'standard') or dict(type='chain_skip')
                print('标准 AI', action, flush=True)
            elif mode == 'manual':
                action = dict(type='chain_react', unit_id=actor.unit_id, action_code='crow_cut', target_unit_id=target.unit_id)
            else:
                action = dict(type='chain_skip')
            battle.perform_action(action)
            self.settle(battle)
            outcomes.append((target.current_hp, target.shields, target.current_mana))
        self.assertLess(outcomes[1][0], outcomes[0][0])
        self.assertEqual(outcomes[1][1], 0)
        self.assertEqual(action.get('action_code'), 'crow_cut')
        self.assertEqual(action.get('target_unit_id'), enemy.unit_id)
        self.assertEqual(outcomes[2], outcomes[1])

    def advance_to(self, battle, unit):
        for _ in range(24):
            if battle.pending_chain is None or battle.pending_chain.current_unit_id() == unit.unit_id:
                break
            battle.perform_action(dict(type='chain_skip'))
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), unit.unit_id)
