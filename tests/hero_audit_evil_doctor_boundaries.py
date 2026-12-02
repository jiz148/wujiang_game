"""Boundary checks for Evil Doctor recipients that do not take a hero slot."""

from hero_audit_evil_doctor_turns import EvilDoctorTurns
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class EvilDoctorBoundaries(EvilDoctorTurns):
    def stimulant_summon_turn(self):
        battle = core.Battle(width=10, height=10)
        ellie, doctor, enemy = (create_hero('ellie', 1), create_hero('excel_r144', 1),
                                 create_hero('excel_r031', 2))
        for unit, cell in ((ellie, core.Position(5, 4)), (doctor, core.Position(4, 4)),
                           (enemy, core.Position(8, 7))):
            battle.add_unit(unit, cell)
        battle.configure_turn_order([ellie.unit_id, doctor.unit_id, enemy.unit_id])
        battle.start_battle()
        battle.perform_action(dict(type='skill', unit_id=ellie.unit_id, skill_code='medusa', x=5, y=5))
        self.settle(battle)
        medusa = next(unit for unit in battle.player_units(1) if unit.hero_code == 'medusa')
        self.assertEqual(battle.unit_turn_slot_id(medusa), ellie.unit_id)
        self.advance_to(battle, doctor)
        doctor.current_mana = 3
        self.cast(battle, doctor, 'stimulant', medusa)
        self.assertEqual(medusa.stat('attack'), 5)
        self.advance_to(battle, enemy)
        self.assertEqual(medusa.stat('attack'), 5)
        self.advance_to(battle, ellie)
        self.assertTrue(medusa.turn_ready)
        self.assertEqual(medusa.stat('attack'), 4)
        self.advance_to(battle, doctor)
        self.advance_to(battle, ellie)
        self.assertEqual(medusa.stat('attack'), 3)

    def wall_ally_geometry(self):
        for pos, expected in ((core.Position(3, 4), True), (core.Position(3, 5), False),
                              (core.Position(1, 4), False)):
            with self.subTest(doctor_pos=pos):
                battle = core.Battle(width=10, height=10)
                enemy, doctor, ally = (create_hero('excel_r031', 2), create_hero('excel_r144', 1),
                                       create_hero('bard', 1))
                for unit, cell in ((enemy, core.Position(4, 4)), (doctor, pos), (ally, core.Position(5, 4))):
                    battle.add_unit(unit, cell)
                battle.configure_turn_order([enemy.unit_id, doctor.unit_id, ally.unit_id])
                battle.start_battle()
                ally.max_health = ally.current_hp = 8
                doctor.current_mana = 2
                battle.perform_action(dict(type='attack', unit_id=enemy.unit_id, target_unit_id=ally.unit_id))
                offered = [option for option in battle.reaction_snapshot_for(doctor)['actions']
                           if option['action_code'] == 'light_wall']
                self.assertEqual(bool(offered), expected)
                if not expected:
                    self.settle(battle)
                    self.assertLess(ally.current_hp, 8)
                    self.assertEqual(doctor.current_mana, 2)
                    continue
                self.assertIn(ally.unit_id, offered[0]['preview']['target_unit_ids'])
                self.assertEqual(doctor.get_skill('light_wall').chain_speed, 2)
                if battle.pending_chain.current_unit_id() == ally.unit_id:
                    battle.perform_action(dict(type='chain_skip'))
                self.assertEqual(battle.pending_chain.current_unit_id(), doctor.unit_id)
                battle.perform_action(dict(type='chain_react', unit_id=doctor.unit_id, action_code='light_wall',
                                           target_unit_ids=[ally.unit_id]))
                self.settle(battle)
                self.assertEqual((ally.current_hp, doctor.current_mana, ally.temporary_shields), (8, 1, 0))
