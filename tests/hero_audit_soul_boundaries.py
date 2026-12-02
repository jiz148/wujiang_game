"""Run the preserved control slot and actual actions inside the nine-square area."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SoulBoundaries(GoldHornAudit):
    compare = GreatGodChoices.compare

    def control_board(self):
        soul = create_hero('excel_r078', 1)
        target = create_hero('excel_r031', 2)
        ally = create_hero('excel_r102', 1)
        interior, exterior = (create_hero('elite_soldier', 2) for _ in range(2))
        battle = self.make_board([(soul, 5, 5), (target, 8, 5), (ally, 7, 5),
                                 (interior, 9, 6), (exterior, 10, 6)], (soul, target, ally, interior, exterior))
        target.max_health = target.current_hp = 12
        soul.current_mana = 2
        self.assertIs(battle.current_turn_unit(), soul)
        return battle, soul, target, ally, interior, exterior

    def bounded_actions_and_actual_expiry(self):
        battle, soul, target, ally, interior, exterior = self.control_board()
        slot = battle.unit_turn_slot_id(target)
        battle.perform_action(dict(type='skill', unit_id=soul.unit_id, skill_code='soul_control',
                                   target_unit_id=target.unit_id, **target.position.to_dict()))
        self.settle(battle)
        self.assertEqual((target.player_id, battle.unit_turn_slot_id(target), soul.current_mana), (1, slot, 1))
        self.assertIsNone(battle.winner)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), target)
        action = next(entry for entry in battle.action_snapshot_for(target)['actions'] if entry.get('code') == 'shensu')
        self.assertTrue(action['available'])
        battle.perform_action(dict(type='skill', unit_id=target.unit_id, skill_code='shensu'))
        self.settle(battle)
        self.assertTrue(target.has_status('神速'))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=target.unit_id, x=10, y=5))
        battle.perform_action(dict(type='move', unit_id=target.unit_id, x=9, y=5))
        self.settle(battle)
        self.assertEqual(target.position, core.Position(9, 5))
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='attack', unit_id=target.unit_id, target_unit_id=exterior.unit_id))
        inside_hp = interior.current_hp
        battle.perform_action(dict(type='attack', unit_id=target.unit_id, target_unit_id=interior.unit_id))
        self.settle(battle)
        self.assertLess(interior.current_hp, inside_hp)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual((target.get_status('操纵').duration, target.player_id), (2, 1))
        self.advance(battle, ally)
        before = target.current_hp
        battle.perform_action(dict(type='skill', unit_id=ally.unit_id, skill_code='pierce',
                                   cells=[{'x': 8, 'y': 5}, {'x': 9, 'y': 5}]))
        self.settle(battle)
        self.assertEqual(target.current_hp, before)
        self.advance(battle, target)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertEqual((target.get_status('操纵').duration, target.player_id), (1, 1))
        self.advance(battle, target)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertFalse(target.has_status('操纵'))
        self.assertEqual((target.player_id, battle.unit_turn_slot_id(target)), (2, slot))
        atomic_json(Path('outcome.json'), dict(hp=target.current_hp, slot=slot, ticks=[2, 1, None], restored_player=2))

    def targeted_skill_stays_inside(self):
        soul, controlled = create_hero('excel_r078', 1), create_hero('excel_r102', 2)
        exterior, interior = (create_hero('bard', 2) for _ in range(2))
        battle = self.make_board([(soul, 5, 5), (controlled, 8, 5), (exterior, 10, 5),
                                 (interior, 9, 6)], (soul, controlled, exterior, interior))
        for unit in (exterior, interior):
            unit.current_mana = 3
        controlled.current_mana = 2
        battle.perform_action(dict(type='skill', unit_id=soul.unit_id, skill_code='soul_control',
                                   target_unit_id=controlled.unit_id, **controlled.position.to_dict()))
        self.settle(battle)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), controlled)
        skill = controlled.get_skill('large_drain_mana')
        self.assertLessEqual(battle.distance_between_units(controlled, exterior),
                             skill.direct_unit_target_range(battle, controlled))
        base = dict(type='skill', unit_id=controlled.unit_id, skill_code=skill.code)
        with self.assertRaises(core.ActionError):
            battle.perform_action(base | dict(target_unit_id=exterior.unit_id, **exterior.position.to_dict()))
        self.assertEqual((controlled.current_mana, exterior.current_mana), (2, 3))
        battle.perform_action(base | dict(target_unit_id=interior.unit_id, **interior.position.to_dict()))
        self.settle(battle)
        self.assertEqual(interior.current_mana, 2)
        self.assertEqual(exterior.current_mana, 3)

    def another_reaction_move_does_not_refund(self):
        soul, hisoka = create_hero('excel_r078', 1), create_hero('excel_r156', 2)
        battle = self.make_board([(soul, 5, 5), (hisoka, 7, 5)], (soul, hisoka))
        soul.current_mana = 2
        battle.perform_action(dict(type='skill', unit_id=soul.unit_id, skill_code='soul_control',
                                   target_unit_id=hisoka.unit_id, **hisoka.position.to_dict()))
        self.assertEqual(battle.pending_chain.current_unit_id(), hisoka.unit_id)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=7, y=6))
        self.settle(battle)
        self.assertEqual(hisoka.position, core.Position(7, 6))
        self.assertEqual((hisoka.player_id, soul.current_mana), (2, 1))
        self.assertFalse(hisoka.has_status('操纵'))
