"""Freeze the original area and separate current occupants from declared recipients."""
from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class AreaRecipients(Factory):
    def window_occupants_change(self):
        spec = self.audit_spec
        skill = spec['skill']
        battle = core.Battle(width=14, height=11)
        actor = create_hero(spec['hero'], 1)
        stay, leave, enter = [create_hero('bard', 2) for _ in range(3)]
        exit_cell, entry_start = ((5, 4), (6, 4)) if skill == 'moon_pulse' else (
            ((5, 2), (6, 2)) if skill == 'moon_flash' else ((6, 3), (6, 4)))
        for unit, cell in ((actor, (3, 3)), (stay, (4, 3)), (leave, (5, 3)), (enter, entry_start)):
            battle.add_unit(unit, core.Position(*cell))
        battle.configure_turn_order([actor.unit_id, stay.unit_id, leave.unit_id, enter.unit_id])
        battle.start_battle()
        for unit in (stay, leave, enter):
            unit.base_stats.defense = 1
            unit.max_health = unit.current_hp = 5
        if skill == 'great_strength':
            battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='kings_way'))
            self.settle(battle)
            self.assertEqual(actor.mana_points, 8)
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code=skill, **spec['area_choice']))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(set(chain.queued_action.target_unit_ids) - {actor.unit_id}, {stay.unit_id, leave.unit_id})
        former_position = leave.position
        battle.move_unit(leave, core.Position(*exit_cell), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enter, former_position, via_skill=True, forced=True, triggered_by_reaction=True)
        self.settle(battle)
        if skill == 'moon_flash':
            self.assertIsNotNone(stay.get_status('闪光弹'))
            self.assertEqual(stay.current_hp, 5)
            self.assertIsNone(leave.get_status('闪光弹'))
            self.assertIsNone(enter.get_status('闪光弹'))
        else:
            self.assertLess(stay.current_hp, 5)
        self.assertEqual(leave.current_hp, 5)
        self.assertEqual(enter.current_hp, 5)
