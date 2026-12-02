"""Audits of the Evil Doctor's declared recipients and turn-driven effects."""

import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class EvilDoctorAudit(Factory):
    def doctor_board(self, *, units=30, enemy_code='excel_r031'):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        doctor = create_hero('excel_r144', 1)
        enemy = create_hero(enemy_code, 2)
        stay = create_hero('excel_r031', 1)
        leave, enter = (create_hero('elite_soldier', 1) for _ in range(2))
        for unit, cell in ((doctor, core.Position(4, 4)), (enemy, core.Position(4, 6)),
                           (stay, core.Position(5, 4)), (leave, core.Position(7, 4)),
                           (enter, core.Position(8, 3))):
            battle.add_unit(unit, cell)
        for i in range(units - 5):
            background = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(background, core.Position(1 + i % 12, 12 + i // 12))
        battle.configure_turn_order([doctor.unit_id, enemy.unit_id, stay.unit_id])
        battle.start_battle()
        return battle, doctor, enemy, stay, leave, enter

    @staticmethod
    def skill(actor, code, target=None):
        payload = dict(type='skill', unit_id=actor.unit_id, skill_code=code)
        if target is not None:
            payload['target_unit_id'] = target.unit_id
        return payload

    def ritual_declared_recipients(self):
        battle, doctor, enemy, stay, leave, enter = self.doctor_board(enemy_code='excel_r156')
        stay.current_hp = 0.2
        originals = {unit.unit_id: unit.current_hp for unit in (enemy, leave, enter)}
        self.save_board(battle, doctor, '三十单位，仪式范围内有一濒危队友和一名边界内友军',
                        intended_skill='medical_ritual')
        battle.perform_action(self.skill(doctor, 'medical_ritual'))
        chain = battle.pending_chain
        self.assertIsNotNone(chain)
        self.assertEqual(chain.current_unit_id(), enemy.unit_id)
        battle.move_unit(leave, core.Position(8, 4), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enter, core.Position(7, 3), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=enemy.unit_id,
                                   action_code='hisoka_reactive_move', x=4, y=7))
        self.settle(battle)
        self.assertEqual(enemy.position, core.Position(4, 7))
        for unit in (doctor, stay):
            self.assertAlmostEqual(unit.current_hp, unit.max_health / 16, places=4)
            self.assertTrue(unit.has_status('病医仪式'))
        for unit in (enemy, leave, enter):
            self.assertEqual(unit.current_hp, originals[unit.unit_id], unit.unit_id)
            self.assertFalse(unit.has_status('病医仪式'), unit.unit_id)
        self.assertEqual(set(chain.queued_action.target_unit_ids), {doctor.unit_id, stay.unit_id, leave.unit_id})
