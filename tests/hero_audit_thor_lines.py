"""Use two real chain windows to test Thor's declared line recipients."""
from pathlib import Path

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class ThorLineAudit(Factory):
    def check_declared_line(self):
        code = self.audit_spec['skill']
        rage = code == 'thor_rage_impact'
        battle = core.Battle(width=15, height=15)
        thor = create_hero('excel_r143', 1)
        stay = create_hero('excel_r031', 2)
        leave, enter = (create_hero('elite_soldier', 2) for _ in range(2))
        ally = create_hero('elite_soldier', 1)
        leave_cell = core.Position(7 if rage else 8, 4)
        enter_cell = core.Position(7, 5) if rage else core.Position(9, 4)
        for unit, cell in ((thor, core.Position(3, 4)), (stay, core.Position(5, 4)),
                           (leave, leave_cell), (enter, enter_cell), (ally, core.Position(6, 4))):
            battle.add_unit(unit, cell)
        immune = None
        if not rage:
            immune = create_hero('elite_soldier', 2)
            immune.attribute = '雷'
            battle.add_unit(immune, core.Position(7, 4))
        for i in range(30 - len(battle.all_units())):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 11 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        recipients = [('stay', stay), ('leave', leave), ('enter', enter), ('ally', ally)]
        if immune is not None:
            recipients.append(('immune', immune))
        for _, unit in recipients:
            unit.max_health = unit.current_hp = 10
        payload = dict(type='skill', unit_id=thor.unit_id, skill_code=code,
                       cells=[dict(x=x, y=4) for x in range(4, 8 if rage else 9)])
        self.save_board(battle, thor, '原声明含两个敌方对象，另有区内友军及潜在新入区者')
        before_mana = thor.current_mana
        battle.perform_action(payload)
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(set(chain.queued_action.target_unit_ids), {stay.unit_id, leave.unit_id})
        exit_cell = core.Position(8, 4) if rage else core.Position(8, 5)
        battle.move_unit(leave, exit_cell, via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enter, leave_cell, via_skill=True, forced=True, triggered_by_reaction=True)
        self.settle(battle)
        rows = {label: dict(hp=unit.current_hp, locked=unit.has_status('毁灭电击')) for label, unit in recipients}
        atomic_json(Path('thor-line.json'), dict(recipients=rows, landing=thor.position.to_dict(), mana=thor.current_mana))
        self.assertEqual(thor.current_mana, before_mana - 1)
        self.assertLess(stay.current_hp, 10)
        self.assertEqual(stay.has_status('毁灭电击'), not rage)
        for label, observed in rows.items():
            if label != 'stay':
                self.assertEqual(observed, dict(hp=10, locked=False), label)
        self.assertEqual(thor.position, core.Position(3, 4))
