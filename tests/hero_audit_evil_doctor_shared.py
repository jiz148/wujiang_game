"""Same-board choices for the Evil Doctor's common movement and defense."""

import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from hero_audit_evil_doctor import EvilDoctorAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class EvilDoctorShared(EvilDoctorAudit):
    def board(self, *, defending):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        doctor = create_hero('excel_r144', 1)
        enemy = create_hero('elite_soldier', 2)
        reserve = create_hero('elite_soldier', 2)
        battle.add_unit(doctor, core.Position(3, 4))
        battle.add_unit(enemy, core.Position(4 if defending else 10, 4))
        battle.add_unit(reserve, core.Position(14, 1))
        for i in range(27):
            background = create_hero('elite_soldier', 1)
            battle.add_unit(background, core.Position(1 + i % 12, 12 + i // 12))
        first, second = (enemy, doctor) if defending else (doctor, enemy)
        battle.configure_turn_order([first.unit_id, second.unit_id, reserve.unit_id])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), first)
        return battle, doctor, enemy

    @staticmethod
    def restore():
        return CatChoiceAudit.restore(gzip.decompress(Path('opportunity.pkl.gz').read_bytes()))

    def speed_finish(self):
        battle, doctor, enemy = self.board(defending=False)
        doctor.current_mana = doctor.max_mana()
        enemy.current_hp, enemy.current_mana = 0.05, 0
        before = doctor.normal_move_distance()
        mana = doctor.current_mana
        pos = doctor.position
        landing = core.Position(7, 4)
        normal = battle.reachable_positions(doctor, max_distance=before, use_movement_cost=True)
        self.assertNotIn(landing, normal)
        self.save_board(battle, doctor, '七格外有残血敌兵，神速后能在同轮走到普攻范围')
        cast = self.skill(doctor, 'shensu')
        walk = dict(type='move', unit_id=doctor.unit_id, **landing.to_dict())
        strike = dict(type='attack', unit_id=doctor.unit_id, target_unit_id=enemy.unit_id)
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual((doctor.current_mana, doctor.position, doctor.normal_move_distance()), (mana - 1, pos, before + 3))
        self.assertFalse(doctor.get_skill('shensu').can_use(battle, doctor, cast)[0])
        battle.perform_action(walk)
        self.settle(battle)
        self.assertEqual(doctor.position, landing)
        self.assertFalse(doctor.has_status('神速'))
        battle.perform_action(strike)
        self.settle(battle)
        self.assertFalse(enemy.alive)

        restored = self.restore()
        victim = restored.get_unit(enemy.unit_id)
        choices = []
        for _ in range(5):
            action, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
            choices.append(action)
            restored.perform_action(action)
            self.settle(restored)
            if not victim.alive or action['type'] == 'end_turn':
                break
        atomic_json(Path('doctor-speed.json'), dict(manual=[cast, walk, strike], manual_kill=True,
                    standard_actions=choices, standard_kill=not victim.alive))
        self.assertIn('shensu', [action.get('skill_code') for action in choices])
        self.assertFalse(victim.alive)

    def wall_save(self):
        battle, doctor, enemy = self.board(defending=True)
        doctor.current_hp, doctor.current_mana = 0.25, 2
        enemy.base_stats.attack = 10
        attack = dict(type='attack', unit_id=enemy.unit_id, target_unit_id=doctor.unit_id)
        battle.perform_action(attack)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), doctor.unit_id)
        options = battle.reaction_snapshot_for(doctor)['actions']
        self.assertIn('light_wall', [option['action_code'] for option in options])
        self.save_board(battle, doctor, '正式致命普攻已声明，持两魔的医师有光墙响应')
        self.settle(battle)
        self.assertFalse(doctor.alive)

        manual = self.restore()
        target = manual.get_unit(doctor.unit_id)
        cast = dict(type='chain_react', unit_id=doctor.unit_id, action_code='light_wall',
                    target_unit_ids=[doctor.unit_id])
        manual.perform_action(cast)
        self.settle(manual)
        result = (target.current_hp, target.current_mana, target.temporary_shields)
        self.assertEqual(result, (0.25, 1, 0))
        self.assertTrue(target.alive)

        restored = self.restore()
        target = restored.get_unit(doctor.unit_id)
        action = ai.choose_chain_reaction(restored, target, restored.reaction_snapshot_for(target)['actions'], 'standard')
        atomic_json(Path('doctor-wall.json'), dict(manual=cast, standard=action, manual_result=result))
        self.assertEqual(action.get('action_code'), 'light_wall')
        restored.perform_action(action)
        self.settle(restored)
        actual = (target.current_hp, target.current_mana, target.temporary_shields)
        atomic_json(Path('doctor-wall.json'), dict(manual=cast, standard=action, manual_result=result, standard_result=actual))
        self.assertEqual(actual, result)
