"""Compare each of Thor's three line attacks on a favorable 30-unit board."""
import gzip
from pathlib import Path
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools import ai_stress_state as snapshots


class ThorChoiceAudit(Factory):
    def choose_hammer(self):
        self.compare_line('thor_heavy_hammer', [5], [5], obstacle=True, thunder=True)

    def choose_rage(self):
        self.compare_line('thor_rage_impact', [6, 7, 8], [5, 6, 7, 8], obstacle=False, thunder=True)

    def choose_lightning(self):
        self.compare_line('thor_destroy_lightning', [7, 9], [5, 6, 7, 8, 9], obstacle=False, thunder=False)

    def compare_line(self, code, target_columns, line_columns, *, obstacle, thunder):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        thor = create_hero('excel_r143', 1)
        battle.add_unit(thor, core.Position(4, 4))
        enemies = []
        for x in target_columns:
            unit = create_hero('excel_r031' if obstacle else 'elite_soldier', 2)
            if thunder:
                unit.attribute = '雷'
            battle.add_unit(unit, core.Position(x, 4))
            enemies.append(unit)
        if obstacle:
            battle.add_unit(create_hero('elite_soldier', 1), core.Position(9, 4))
        for i in range(30 - len(battle.all_units())):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 12 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        for unit in enemies:
            unit.max_health = unit.current_hp = 10
        if obstacle:
            battle.perform_action(dict(type='attack', unit_id=thor.unit_id, target_unit_id=enemies[0].unit_id))
            self.settle(battle)
            self.assertEqual(thor.attacks_used, 1)
            enemies[0].current_mana = 1.5
        ids = [unit.unit_id for unit in enemies]
        self.save_board(battle, thor, '只有靠近射线的预定敌人提供本轮正收益', intended_skill=code)
        before = {unit.unit_id: unit.current_hp for unit in enemies}
        manual = dict(type='skill', unit_id=thor.unit_id, skill_code=code,
                      cells=[dict(x=x, y=4) for x in line_columns])
        expected = self.play_line(battle, thor.unit_id, manual, ids)
        for uid, hp, _ in expected['targets']:
            self.assertLess(hp, before[uid])
        if code == 'thor_rage_impact':
            self.assertEqual(expected['position'], dict(x=9, y=4))
        if code == 'thor_destroy_lightning':
            self.assertTrue(all(locked for _, _, locked in expected['targets']))

        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        restored, _, _, rng, id_counters = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = id_counters
        self.assertEqual(self.health_state(restored, ids), before)
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        actual_before = self.health_state(restored, ids)
        record = dict(manual=manual, manual_result=expected, standard_choice=chosen,
                      enemy_health_before=before, enemy_health_after_choice=actual_before)
        atomic_json(Path('thor-choice.json'), record)
        self.assertEqual(actual_before, before)
        self.assertEqual(chosen.get('skill_code'), code)
        actual = self.play_line(restored, thor.unit_id, chosen, ids)
        atomic_json(Path('thor-choice.json'), record | dict(standard_result=actual))
        self.assertEqual(actual, expected)

    def play_line(self, battle, actor_id, payload, targets):
        victims = [battle.get_unit(uid) for uid in targets]
        battle.perform_action(payload)
        self.settle(battle)
        actor = battle.get_unit(actor_id)
        outcomes = [(unit.unit_id, unit.current_hp, unit.has_status('毁灭电击')) for unit in victims]
        return dict(targets=outcomes, position=actor.position.to_dict(), mana=actor.current_mana)

    @staticmethod
    def health_state(battle, targets):
        return {uid: battle.units[uid].current_hp if uid in battle.units else 0 for uid in targets}
