"""Formal lifecycle checks for each delayed Evil Doctor effect."""

from hero_audit_evil_doctor import EvilDoctorAudit
from wujiang.tactical.engine import core


class EvilDoctorTurns(EvilDoctorAudit):
    @staticmethod
    def advance_to(battle, unit):
        for _ in range(len(battle.turn_order_unit_ids) + 1):
            if battle.current_turn_slot_unit_id() == unit.unit_id:
                return
            battle.perform_action({'type': 'end_turn'})
        raise AssertionError(f'未进入 {unit.unit_id} 的进攻回合')

    def cast(self, battle, actor, code, target=None):
        payload = self.skill(actor, code, target)
        battle.perform_action(payload)
        self.settle(battle)
        return payload

    def ritual_expiry(self):
        battle, doctor, enemy, ally, _, _ = self.doctor_board(units=5)
        self.assertIs(battle.current_turn_unit(), doctor)
        watched = ('attack', 'defense', 'speed')
        stats = {unit.unit_id: tuple(unit.stat(stat) for stat in watched) for unit in (doctor, ally)}
        for unit in (doctor, ally):
            unit.max_health = 48
            unit.current_hp = 8
            unit.current_mana = 0
        payload = self.cast(battle, doctor, 'medical_ritual')
        skill = doctor.get_skill('medical_ritual')
        self.assertEqual(skill.uses_this_battle, 1)
        for unit in (doctor, ally):
            self.assertEqual(unit.current_hp, 3)
            self.assertEqual(tuple(unit.stat(stat) for stat in watched), tuple(n + 2 for n in stats[unit.unit_id]))
            self.assertEqual(unit.get_status('病医仪式').duration, 3)
            self.assertTrue(self.damage(battle, enemy, unit).cancelled)
            self.assertTrue(self.heal(battle, unit).cancelled)
            self.assertEqual((unit.current_hp, unit.gain_mana(1), unit.current_mana), (3, 0, 0))

        for expected in (2, 1, 0):
            battle.perform_action({'type': 'end_turn'})
            self.advance_to(battle, enemy)
            self.assertEqual(self.ritual_duration(doctor), expected)
            self.assertEqual(self.ritual_duration(ally), expected + 1)
            self.advance_to(battle, ally)
            self.assertEqual(self.ritual_duration(ally), expected + 1)
            battle.perform_action({'type': 'end_turn'})
            self.assertEqual(self.ritual_duration(ally), expected)
            self.advance_to(battle, doctor)

        for unit in (doctor, ally):
            self.assertEqual(tuple(unit.stat(stat) for stat in watched), stats[unit.unit_id])
            self.assertEqual(self.damage(battle, enemy, unit).actual_damage, 1)
            self.assertEqual(unit.current_hp, 2)
            self.assertFalse(self.heal(battle, unit).cancelled)
            self.assertEqual(unit.current_hp, 3)
            self.assertEqual(unit.gain_mana(1), 1)
        with self.assertRaises(core.ActionError):
            battle.perform_action(payload)
        self.assertEqual(skill.uses_this_battle, 1)

    @staticmethod
    def ritual_duration(unit):
        status = unit.get_status('病医仪式')
        return status.duration if status is not None else 0

    @staticmethod
    def damage(battle, source, target):
        return battle.resolve_damage(core.DamageContext(source=source, target=target,
            attack_power=0, raw_damage=1, is_skill=True, action_name='仪式无伤与到期对照'))

    @staticmethod
    def heal(battle, target):
        return battle.heal(core.HealContext(source=target, target=target, amount=1,
                                          action_name='仪式禁回复与到期对照'))

    def mana_lifecycle(self):
        battle, doctor, enemy, _, _, _ = self.doctor_board(units=5)
        doctor.current_mana = 0
        payload = self.cast(battle, doctor, 'malicious_mana', doctor)
        self.assertEqual(doctor.current_mana, doctor.max_mana())
        self.assertTrue(doctor.has_status('恶意回魔后遗症'))
        before_enemy = enemy.current_mana
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(doctor, 'malicious_mana', enemy))
        self.assertEqual(enemy.current_mana, before_enemy)
        self.assertEqual(doctor.get_skill('malicious_mana').uses_this_turn, 1)
        self.assertEqual(doctor.gain_mana(1), 0)
        for expected in (2, 0):
            battle.perform_action({'type': 'end_turn'})
            self.assertEqual(doctor.current_mana, expected)
            self.advance_to(battle, doctor)
            self.assertEqual(doctor.current_mana, expected)
            self.assertEqual(doctor.has_status('恶意回魔后遗症'), expected > 0)
        self.assertEqual(doctor.gain_mana(1), 1)
        self.assertEqual(doctor.current_mana, 1)
        self.assertTrue(doctor.get_skill('malicious_mana').can_use(battle, doctor, payload)[0])

    def torture_motion(self):
        battle, doctor, enemy, ally, _, _ = self.doctor_board(units=5)
        enemy.max_health = enemy.current_hp = 10
        enemy.base_stats.defense = 3
        initial_speed = enemy.stat('speed')
        self.cast(battle, doctor, 'torture_wheel', enemy)
        self.assertEqual((enemy.current_hp, enemy.stat('speed')), (10, initial_speed + 3))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(doctor, 'torture_wheel', ally))
        self.assertFalse(ally.has_status('拷问轮'))
        self.assertEqual(doctor.get_skill('torture_wheel').uses_this_turn, 1)
        self.advance_to(battle, enemy)
        with self.assertRaises(core.ActionError):
            battle.perform_action(dict(type='move', unit_id=enemy.unit_id, x=4, y=4))
        self.assertEqual((enemy.position, enemy.current_hp), (core.Position(4, 6), 10))
        battle.perform_action(dict(type='move', unit_id=enemy.unit_id, x=5, y=6))
        self.settle(battle)
        self.assertEqual((enemy.position, enemy.current_hp), (core.Position(5, 6), 9.5))
        battle.move_unit(enemy, core.Position(6, 6), via_skill=True, forced=True, triggered_by_reaction=True)
        self.settle(battle)
        self.assertEqual((enemy.position, enemy.current_hp), (core.Position(6, 6), 9))
        self.assertEqual(enemy.stat('speed'), initial_speed + 3)

    def stimulant_lifecycle(self):
        battle, doctor, _, ally, _, _ = self.doctor_board(units=5)
        doctor.current_mana = 4
        ally.base_stats.attack = 3
        self.cast(battle, doctor, 'stimulant', ally)
        self.assertEqual((doctor.current_mana, ally.stat('attack')), (2.5, 5))
        with self.assertRaises(core.ActionError):
            battle.perform_action(self.skill(doctor, 'stimulant', doctor))
        self.assertEqual(doctor.current_mana, 2.5)
        self.assertFalse(doctor.has_status('兴奋剂'))
        self.assertEqual(doctor.get_skill('stimulant').uses_this_turn, 1)
        for modifier in (1, 0, -1, -2, -3, -4, -4):
            self.advance_to(battle, ally)
            self.assertEqual(ally.get_status('兴奋剂').attack_change, modifier)
            self.assertEqual(ally.stat('attack'), max(1, 3 + modifier))
            battle.perform_action({'type': 'end_turn'})
            self.advance_to(battle, doctor)
            self.assertEqual(ally.get_status('兴奋剂').attack_change, modifier)
