"""Compare formal Taunt with standard AI choices on two directed boards."""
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


class CatChoiceAudit(Factory):
    def choose_against_enemy_group(self):
        self.compare_taunt(should_cast=True)

    def hold_near_friendly_group(self):
        self.compare_taunt(should_cast=False)

    def compare_taunt(self, *, should_cast):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=14, height=14)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        cat = create_hero('excel_r142', 1)
        nearby_side = 2 if should_cast else 1
        nearby = [create_hero('excel_r031', nearby_side) for _ in range(3)]
        distant = create_hero('elite_soldier', 3 - nearby_side)
        battle.add_unit(cat, core.Position(3, 4))
        for unit, cell in zip(nearby, (core.Position(6, 4), core.Position(5, 6), core.Position(7, 3))):
            battle.add_unit(unit, cell)
        battle.add_unit(distant, core.Position(12, 5))
        for i in range(25):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 10 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        battle.perform_action(dict(type='move', unit_id=cat.unit_id, x=4, y=4))
        self.assertEqual(cat.position, core.Position(4, 4))
        ids = [unit.unit_id for unit in nearby]
        self.save_board(battle, cat, '猫叔已移动，怒吼区内三人属于同一阵营', nearby_side=nearby_side)
        control = dict(type='skill', unit_id=cat.unit_id, skill_code='cat_taunt_roar')
        expected = self.perform_and_count(battle, control, ids)
        self.assertEqual(expected, 3)
        self.assertFalse(distant.has_status('嘲讽之吼'))

        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        restored = self.restore(raw)
        manual_harden = None
        if not should_cast:
            guard, mana = self.read_guard_and_mana(restored, cat.unit_id)
            harden = dict(type='skill', unit_id=cat.unit_id, skill_code='harden')
            self.perform_and_count(restored, harden, ids)
            manual_harden = self.read_guard_and_mana(restored, cat.unit_id)
            self.assertEqual(manual_harden, (guard + 1, mana - 1))
            restored = self.restore(raw)
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        casts = chosen.get('skill_code') == 'cat_taunt_roar'
        record = dict(manual=control, manual_affected=expected, nearby_side=nearby_side,
                      standard_choice=chosen, manual_harden=manual_harden)
        atomic_json(Path('cat-choice.json'), record)
        self.assertEqual(casts, should_cast)
        actual = self.perform_and_count(restored, chosen, ids)
        self.assertEqual(actual, expected if should_cast else 0)
        record['standard_affected'] = actual
        if not should_cast:
            self.assertEqual(chosen.get('skill_code'), 'harden')
            record['standard_harden'] = self.read_guard_and_mana(restored, cat.unit_id)
            self.assertEqual(record['standard_harden'], manual_harden)
        atomic_json(Path('cat-choice.json'), record)

    @staticmethod
    def restore(raw):
        battle, _, _, rng, counters = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = counters
        return battle

    @staticmethod
    def read_guard_and_mana(battle, uid):
        cat = battle.get_unit(uid)
        return cat.stat('defense'), cat.current_mana

    def perform_and_count(self, battle, payload, ids):
        battle.perform_action(payload)
        self.settle(battle)
        return sum(battle.get_unit(uid).has_status('嘲讽之吼') for uid in ids)
