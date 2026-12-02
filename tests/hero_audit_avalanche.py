"""Check which bodies a declared snow avalanche can affect after reactions."""
from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class Avalanche(Factory):
    def declared_recipients(self):
        battle = core.Battle(width=14, height=10)
        actor = create_hero('excel_r071', 1)
        stay, leave, enter = [create_hero('bard', side) for side in (1, 2, 2)]
        for unit, position in ((actor, (1, 2)), (stay, (4, 2)), (leave, (4, 3)), (enter, (4, 4))):
            battle.add_unit(unit, core.Position(*position))
        battle.configure_turn_order([actor.unit_id, leave.unit_id, stay.unit_id, enter.unit_id])
        battle.start_battle()
        for unit in (stay, leave, enter):
            unit.base_stats.defense = 1
            unit.max_health = unit.current_hp = 5
        cells = [core.Position(x, y) for x in range(2, 8) for y in (2, 3)]
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='snow_avalanche',
                                   cells=[p.to_dict() for p in cells]))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(set(chain.queued_action.target_unit_ids), {stay.unit_id, leave.unit_id})
        battle.move_unit(leave, core.Position(4, 4).offset(1, 0), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enter, core.Position(4, 3), via_skill=True, forced=True, triggered_by_reaction=True)
        self.settle(battle)
        self.assertLess(stay.current_hp, 5)
        self.assertIsNotNone(stay.get_status('雪崩'))
        self.assertEqual(leave.current_hp, 5)
        self.assertIsNone(leave.get_status('雪崩'))
        self.assertEqual(enter.current_hp, 5)
        self.assertIsNone(enter.get_status('雪崩'))
