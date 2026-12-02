"""Check whether standard AI uses Cat's speed buff to reach a finish."""
import gzip
from pathlib import Path
import random

from hero_audit_cat_choice import CatChoiceAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools.ai_stress import atomic_json


class CatSpeedAudit(CatChoiceAudit):
    def reach_wounded_enemy(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=15, height=15)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        cat, foe = create_hero('excel_r142', 1), create_hero('elite_soldier', 2)
        battle.add_unit(cat, core.Position(3, 4))
        battle.add_unit(foe, core.Position(9, 4))
        reserve = create_hero('elite_soldier', 2)
        battle.add_unit(reserve, core.Position(14, 2))
        for i in range(27):
            unit = create_hero('elite_soldier', 1)
            battle.add_unit(unit, core.Position(1 + i % 12, 12 + i // 12))
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_battle()
        foe.current_hp = 0.125
        landing = core.Position(8, 4)
        self.assertNotIn(landing, battle.reachable_positions(cat, max_distance=cat.normal_move_distance()))
        self.save_board(battle, cat, '一名残血敌将距猫叔六格，普通移动后仍差一格', target=foe.unit_id)
        control = [dict(type='skill', unit_id=cat.unit_id, skill_code='shensu'),
                   dict(type='move', unit_id=cat.unit_id, **landing.to_dict()),
                   dict(type='attack', unit_id=cat.unit_id, target_unit_id=foe.unit_id)]
        for action in control:
            battle.perform_action(action)
            self.settle(battle)
        self.assertFalse(foe.alive)

        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        restored = self.restore(raw)
        target = restored.get_unit(foe.unit_id)
        selected = []
        for _ in range(5):
            action, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
            selected.append(action)
            restored.perform_action(action)
            self.settle(restored)
            if not target.alive or action['type'] == 'end_turn':
                break
        atomic_json(Path('speed-choice.json'), dict(manual=control, manual_kill=True,
                                                   standard_actions=selected, standard_kill=not target.alive))
        self.assertIn('shensu', [action.get('skill_code') for action in selected])
        self.assertFalse(target.alive)
