"""Formal movement while Famal combines giant form with temporary flight."""

from pathlib import Path

from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.eagle import EagleSkyFlightStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class FamalFlightAudit(GreatGodChoices):
    def giant_keeps_temporary_flight_through_a_blocker(self):
        actor = create_hero('excel_r163', 1)
        ally = create_hero('elite_soldier', 1)
        enemy = create_hero('bard', 2)
        battle = core.Battle(width=12, height=10)
        for unit, x, y in ((actor, 5, 5), (ally, 6, 5), (enemy, 10, 7)):
            battle.add_unit(unit, core.Position(x, y))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_battle()
        allocation = dict(type='damage_choice', unit_id=actor.unit_id, target_unit_id='4,4,4')
        battle.perform_action(allocation)
        actor.add_status(EagleSkyFlightStatus())

        toggle = dict(type='skill', unit_id=actor.unit_id, skill_code='famal_giant_form')
        battle.perform_action(toggle)
        self.settle(battle)
        self.assertEqual((actor.current_mana, actor.stat('attack'), actor.has_flying), (4, 5, True))
        self.assertTrue(actor.has_status('法玛尔巨大化'))
        self.assertTrue(actor.has_status('天空纽带飞行'))
        move = dict(type='move', unit_id=actor.unit_id, path=[dict(x=6, y=5), dict(x=7, y=5)])
        battle.perform_action(move)
        self.settle(battle)
        self.assertEqual((actor.position, ally.position), (core.Position(7, 5), core.Position(6, 5)))

        battle.perform_action({'type': 'end_turn'})
        self.assertTrue(actor.has_status('法玛尔巨大化'))
        self.assertFalse(actor.has_status('天空纽带飞行'))
        self.assertFalse(actor.has_flying)
        atomic_json(Path('outcome.json'), dict(toggle=toggle, move=move, landing=actor.position.to_dict(),
                                               temporary_flight_after_turn=actor.has_flying))
