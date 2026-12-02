"""Distinguish rescue from spending the ritual with no reachable threat."""

import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_evil_doctor import EvilDoctorAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class EvilDoctorControls(EvilDoctorAudit):
    def preserve_safe_ritual(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=24, height=24)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        doctor, ally, enemy = (create_hero('excel_r144', 1), create_hero('excel_r031', 1),
                             create_hero('excel_r031', 2))
        for unit, cell in ((doctor, core.Position(4, 4)), (ally, core.Position(5, 4)),
                           (enemy, core.Position(22, 22))):
            battle.add_unit(unit, cell)
        for i in range(27):
            battle.add_unit(create_hero('elite_soldier', 1), core.Position(1 + i % 12, 12 + i // 12))
        battle.configure_turn_order([doctor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_battle()
        ally.current_hp = 0.15
        seen = lambda unit: (unit.current_hp, unit.has_status('病医仪式'))
        health_before = [seen(doctor), seen(ally)]
        for unit in (doctor, ally):
            self.assertGreater(battle.distance_between_units(enemy, unit),
                               enemy.normal_move_distance() + enemy.targeting_range())
        self.save_board(battle, doctor, '唯一敌将距医师与濒危友军十余格，下一轮无法接触')
        battle.perform_action({'type': 'end_turn'})
        self.assertEqual([seen(doctor), seen(ally)], health_before)
        self.assertEqual(doctor.get_skill('medical_ritual').uses_this_battle, 0)

        original = CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))
        chosen, _ = ai.choose_turn_bundle_action(original, list(original.current_turn_bundle_units()), 'standard')
        original.perform_action(chosen)
        self.settle(original)
        actual = [seen(original.get_unit(unit.unit_id)) for unit in (doctor, ally)]
        atomic_json(Path('doctor-ritual-hold.json'), dict(manual={'type':'end_turn'}, before=health_before,
                    standard_choice=chosen, standard_result=actual))
        self.assertNotEqual(chosen.get('skill_code'), 'medical_ritual')
        self.assertEqual(actual, health_before)
