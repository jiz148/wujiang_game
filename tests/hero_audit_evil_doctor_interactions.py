"""Real skill declarations against defenses and effects across skills."""

from hero_audit_evil_doctor_turns import EvilDoctorTurns
from wujiang.tactical.heroes.common import MagicImmunityStatus


class EvilDoctorInteractions(EvilDoctorTurns):
    def single_target_defenses(self):
        for defense in ('shield', 'immunity'):
            battle, doctor, enemy, _, _, _ = self.doctor_board(units=5)
            doctor.current_mana = 4
            enemy.current_mana = 0
            stats = (enemy.stat('speed'), enemy.stat('attack'))
            if defense == 'immunity':
                enemy.add_status(MagicImmunityStatus(), source=enemy)
                self.assertTrue(enemy.magic_immunity)
            for code, name in (('malicious_mana', '恶意回魔后遗症'), ('torture_wheel', '拷问轮'),
                               ('stimulant', '兴奋剂')):
                with self.subTest(defense=defense, skill=code):
                    enemy.shields = int(defense == 'shield')
                    self.cast(battle, doctor, code, enemy)
                    self.assertFalse(enemy.has_status(name))
                    self.assertEqual(enemy.current_mana, 0)
                    self.assertEqual((enemy.stat('speed'), enemy.stat('attack')), stats)
                    self.assertEqual(enemy.total_shields(), 0)

    def ritual_does_not_grant_magic_immunity(self):
        battle, doctor, enemy, _, _, _ = self.doctor_board(units=5, enemy_code='excel_r144')
        self.cast(battle, doctor, 'medical_ritual')
        before = (doctor.current_hp, doctor.stat('speed'))
        self.advance_to(battle, enemy)
        self.assertTrue(doctor.has_status('病医仪式'))
        self.assertFalse(doctor.magic_immunity)
        self.cast(battle, enemy, 'torture_wheel', doctor)
        self.assertTrue(doctor.has_status('拷问轮'))
        self.assertEqual((doctor.current_hp, doctor.stat('speed')), (before[0], before[1] + 3))
        self.assertTrue(self.damage(battle, enemy, doctor).cancelled)
        self.assertTrue(self.heal(battle, doctor).cancelled)
