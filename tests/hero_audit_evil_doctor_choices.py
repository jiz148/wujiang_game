"""Manual and standard-AI comparisons from the same signed 30-unit input."""

import gzip
from pathlib import Path
import time

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_evil_doctor_turns import EvilDoctorTurns
from wujiang.tactical.engine import core
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class EvilDoctorChoices(EvilDoctorTurns):
    def favorable_ritual(self):
        battle, doctor, enemy, ally, _, _ = self.doctor_board()
        ally.current_hp = 0.1
        self.compare(battle, doctor, enemy, ally, 'medical_ritual',
                     '区域内队友已濒危，敌将近在两格')

    def favorable_mana(self):
        battle, doctor, enemy, ally, _, _ = self.doctor_board()
        doctor.current_mana = 0
        ally.current_mana = ally.max_mana()
        enemy.current_mana = 0
        self.use_attack(battle, doctor, enemy)
        self.compare(battle, doctor, enemy, doctor, 'malicious_mana',
                     '恶人医师已普攻且零魔，附近敌方也是零魔，队友不缺魔')

    def favorable_torture(self):
        battle, doctor, enemy, ally, leave, _ = self.doctor_board()
        doctor.current_mana = doctor.max_mana()
        ally.current_mana = ally.max_mana()
        ally.attacks_used = ally.attack_actions_per_turn()
        leave.attacks_used = leave.attack_actions_per_turn()
        enemy.current_mana = 0
        self.use_attack(battle, doctor, enemy)
        enemy.current_hp = 2
        self.compare(battle, doctor, enemy, enemy, 'torture_wheel',
                     '医师的普攻已经用完，附近低血敌人一旦移动就会被破坏')

    def favorable_stimulant(self):
        battle, doctor, enemy, ally, leave, _ = self.doctor_board()
        battle.move_unit(enemy, core.Position(5, 5), via_skill=True, forced=True)
        doctor.current_mana = 4
        ally.current_mana = ally.max_mana()
        leave.attacks_used = leave.attack_actions_per_turn()
        self.use_attack(battle, doctor, enemy)
        self.compare(battle, doctor, enemy, ally, 'stimulant',
                     '队友紧邻可攻击的敌将，医师已攻击、队友仍可攻击')

    def compare(self, battle, doctor, enemy, target, code, scene):
        skill = doctor.get_skill(code)
        manual = self.skill(doctor, code, target if code != 'medical_ritual' else None)
        units = [doctor.unit_id, enemy.unit_id, target.unit_id]
        self.save_board(battle, doctor, scene, intended_skill=code, intended=target.unit_id)
        before = self.outcome(battle, units, code)
        battle.perform_action(manual)
        self.settle(battle)
        expected = self.outcome(battle, units, code)
        self.assertEqual(skill.uses_this_battle, 1)
        if code == 'medical_ritual':
            self.assertAlmostEqual(target.current_hp, target.max_health / 16, places=4)
            self.assertTrue(target.has_status('病医仪式'))
        elif code == 'malicious_mana':
            self.assertEqual(target.current_mana, target.max_mana())
            self.assertTrue(target.has_status('恶意回魔后遗症'))
        elif code == 'torture_wheel':
            self.assertTrue(target.has_status('拷问轮'))
            self.assertEqual(target.stat('speed'), before[-1]['speed'] + 3)
        else:
            self.assertEqual(target.stat('attack'), before[-1]['attack'] + 2)
            self.assertEqual(doctor.current_mana, before[0]['mana'] - 1.5)

        restored = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        self.assertEqual(self.outcome(restored, units, code), before)
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        record = dict(manual=manual, manual_result=expected, standard_choice=chosen)
        atomic_json(Path('doctor-choice.json'), record)
        self.assertEqual(self.outcome(restored, units, code), before)
        self.assertEqual(chosen.get('skill_code'), code)
        if code != 'medical_ritual':
            self.assertEqual(chosen.get('target_unit_id'), target.unit_id)
        restored.perform_action(chosen)
        self.settle(restored)
        actual = self.outcome(restored, units, code)
        atomic_json(Path('doctor-choice.json'), record | dict(standard_result=actual))
        self.assertEqual(actual, expected)

    def use_attack(self, battle, doctor, enemy):
        payload = dict(type='attack', unit_id=doctor.unit_id, target_unit_id=enemy.unit_id)
        battle.perform_action(payload)
        self.settle(battle)
        self.assertEqual(doctor.attacks_used, 1)

    @staticmethod
    def outcome(battle, ids, code):
        names = {'medical_ritual': '病医仪式', 'malicious_mana': '恶意回魔后遗症',
                 'torture_wheel': '拷问轮', 'stimulant': '兴奋剂'}
        return [dict(hp=unit.current_hp, mana=unit.current_mana, status=unit.has_status(names[code]),
                     speed=unit.stat('speed'), attack=unit.stat('attack'))
                for uid in ids if (unit := battle.get_unit(uid))]

    def basic_lifesteal(self):
        battle, doctor, enemy, _, _, _ = self.doctor_board()
        doctor.current_hp = 0.5
        enemy.max_health = enemy.current_hp = 10
        self.save_board(battle, doctor, '医师损血且可普攻两格外的满血敌将')
        payload = dict(type='attack', unit_id=doctor.unit_id, target_unit_id=enemy.unit_id)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action(payload)
        self.settle(battle)
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertLess(enemy.current_hp, 10)
        self.assertAlmostEqual(doctor.current_hp, 0.75)
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=len(battle.all_units()),
                    action=payload, selection='正式普攻触发吸血', target=enemy.unit_id, before=0.5,
                    after=doctor.current_hp, samples_wall_cpu_ms=[sample]))
