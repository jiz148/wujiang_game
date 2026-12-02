"""Test the delayed Sphinx punishment at the declared position."""

from pathlib import Path

from hero_audit_raider import RaiderAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class RaiderDelayedEvasion(RaiderAudit):
    def evade_declared_punishment(self):
        battle = core.Battle(width=10, height=10)
        source, target = create_hero('excel_r145', 1), create_hero('excel_r145', 2)
        battle.add_unit(source, core.Position(4, 4))
        battle.add_unit(target, core.Position(5, 4))
        battle.configure_turn_order([source.unit_id, target.unit_id])
        battle.start_battle()
        source.current_mana = 4
        target.max_health = target.current_hp = 8
        target.current_mana = 4
        battle.perform_action(self.targeted(source, 'raider_sphinx_claw', target))
        while battle.pending_chain is not None and battle.pending_damage_choice is None:
            battle.perform_action({'type': 'chain_skip'})
        self.assertIsNotNone(battle.pending_damage_choice)
        self.assertEqual(battle.pending_damage_choice['unit_id'], target.unit_id)
        battle.perform_action(dict(type='damage_choice', unit_id=target.unit_id, target_unit_id='0'))
        self.settle(battle)
        for _ in range(2):
            battle.perform_action({'type': 'end_turn'})
            self.settle(battle)
            self.assertEqual((target.current_hp, target.current_mana), (8, 4))
        self.assertIs(battle.current_turn_unit(), source)
        battle.perform_action({'type': 'end_turn'})
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.queued_action.display_name, '斯芬克斯之爪惩戒')
        self.assertEqual(battle.pending_chain.current_unit_id(), target.unit_id)
        response = dict(type='chain_react', unit_id=target.unit_id, action_code='evasion', x=5, y=5)
        self.assertIn('evasion', [option['action_code'] for option in battle.reaction_snapshot_for(target)['actions']])
        old_cell = target.position
        battle.perform_action(response)
        self.settle(battle)
        actual = dict(hp=target.current_hp, mana=target.current_mana, cell=target.position.to_dict())
        atomic_json(Path('outcome.json'), dict(declared_cell=old_cell.to_dict(), response=response, actual=actual))
        self.assertEqual(target.position, core.Position(5, 5))
        self.assertEqual(target.current_hp, 8)
        self.assertEqual(target.current_mana, 3.5)
        self.assertFalse(source.has_status('斯芬克斯之爪预言'))
