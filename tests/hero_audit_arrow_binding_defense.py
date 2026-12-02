"""Independent defenses for two real recipients of Binding Shot."""

from pathlib import Path

from hero_audit_arrow_binding import ArrowBindingAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ArrowBindingDefenseAudit(ArrowBindingAudit):
    def primary_evasion_does_not_erase_the_original_collateral(self):
        actor, defender, collateral = (create_hero(code, side) for code, side in (
            ('excel_r167', 1), ('excel_r167', 2), ('bard', 2)))
        battle = self.make_board([(actor, 5, 5), (defender, 7, 5), (collateral, 9, 5)], (actor, defender, collateral))
        defender.current_hp = defender.max_health = collateral.current_hp = collateral.max_health = 8
        defender.current_mana = 1
        collateral.shields = 1
        cast = self.cast(actor, defender)
        battle.perform_action(cast)
        self.assertIsNotNone(battle.pending_chain)
        self.assertCountEqual(battle.pending_chain.queued_action.target_unit_ids, [defender.unit_id, collateral.unit_id])
        options = battle.pending_chain.options_by_unit
        self.assertIn('evasion', {option.action_code for option in options[defender.unit_id]})
        while battle.pending_chain is not None and battle.pending_chain.current_unit_id() != defender.unit_id:
            battle.perform_action({'type': 'chain_skip'})
        evade = dict(type='chain_react', unit_id=defender.unit_id, action_code='evasion', x=7, y=4)
        self.play(battle, evade)
        atomic_json(Path('outcome.json'), dict(cast=cast, evade=evade, defender_hp=defender.current_hp,
                    defender_locked=defender.has_status('束缚击封锁'), collateral_hp=collateral.current_hp,
                    collateral_locked=collateral.has_status('束缚击封锁'), collateral_shields=collateral.total_shields()))
        self.assertEqual((defender.position, defender.current_hp, defender.current_mana), (core.Position(7, 4), 8, 0.5))
        self.assertFalse(defender.has_status('束缚击封锁'))
        self.assertEqual((collateral.current_hp, collateral.total_shields(), collateral.get_status('束缚击封锁').duration),
                         (8, 0, 3))
