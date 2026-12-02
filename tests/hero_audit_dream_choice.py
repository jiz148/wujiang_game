"""Let the standard AI choose whether to hold the fast pursuer with Yawn."""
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


class DreamChoice(Factory):
    def hold_pursuer(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=14, height=14)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        caster = create_hero('excel_r095', 1)
        pursuer = create_hero('excel_r031', 2)
        blocker = create_hero('elite_soldier', 2)
        battle.add_unit(caster, core.Position(2, 3))
        battle.add_unit(pursuer, core.Position(3, 6))
        battle.add_unit(blocker, core.Position(4, 3))
        for i in range(27):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 12, 10 + i // 12))
        turn_order = [caster.unit_id, pursuer.unit_id, blocker.unit_id]
        turn_order.extend(unit.unit_id for unit in battle.all_units() if unit.unit_id not in turn_order)
        battle.configure_turn_order(turn_order)
        battle.start_battle()
        pursuer.base_stats.speed = 5
        pursuer.current_mana = 3
        blocker.base_stats.defense = 6
        blocker.base_stats.speed = 1
        blocker.current_mana = 0
        caster.current_mana = 1
        battle.perform_action(dict(type='move', unit_id=caster.unit_id, x=3, y=3))
        battle.perform_action(dict(type='attack', unit_id=caster.unit_id,
                                   target_unit_id=blocker.unit_id))
        self.settle(battle)
        self.assertTrue(blocker.alive)
        self.assertEqual(caster.position, core.Position(3, 3))
        self.assertEqual(pursuer.current_hp, 1)
        self.save_board(battle, caster, '梦魔已正式移动和普攻，满血高速追兵下一轮行动',
                        pursuer=pursuer.unit_id, blocker=blocker.unit_id)

        manual = dict(type='skill', unit_id=caster.unit_id, skill_code='yawn',
                      target_unit_id=pursuer.unit_id)
        criteria = self.settle_and_observe(battle, caster, pursuer, manual)
        self.assertEqual(criteria, dict(locked=True, mana=2, hp=1, caster_mana=1))

        raw = gzip.decompress(Path('opportunity.pkl.gz').read_bytes())
        restored, uid, metadata, rng, ids = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        caster = restored.get_unit(uid)
        pursuer = restored.get_unit(metadata['pursuer'])
        chosen, _ = ai.choose_turn_bundle_action(restored, list(restored.current_turn_bundle_units()), 'standard')
        atomic_json(Path('choice.json'), dict(manual=manual, manual_result=criteria, standard_choice=chosen))
        self.assertEqual((chosen.get('skill_code'), chosen.get('target_unit_id')),
                         ('yawn', pursuer.unit_id))
        actual = self.settle_and_observe(restored, caster, pursuer, chosen)
        atomic_json(Path('choice.json'), dict(manual=manual, manual_result=criteria,
                                             standard_choice=chosen, standard_result=actual))
        self.assertEqual(actual, criteria)

    def settle_and_observe(self, battle, caster, pursuer, payload):
        battle.perform_action(payload)
        self.settle(battle)
        battle.perform_action(dict(type='end_turn'))
        self.assertEqual(battle.active_turn_unit_id, pursuer.unit_id)
        return dict(locked=pursuer.cannot_move, mana=pursuer.current_mana,
                    hp=pursuer.current_hp, caster_mana=caster.current_mana)
