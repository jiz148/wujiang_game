"""Compare printed opening mana with the separate mana-cap trait at real entry."""
from pathlib import Path
import time
import unittest

from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class StartingMana(unittest.TestCase):
    def enters_below_cap(self):
        spec = self.audit_spec
        battle = core.Battle(width=20, height=15)
        actor = create_hero(spec['hero'], 1)
        for i in range(29):
            background = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(background, core.Position(1 + i % 15, 11 + i // 15))
        initial, cap = spec['opening_mana'], spec['mana_cap']
        self.assertEqual(actor.current_mana, initial)
        self.assertEqual(actor.max_mana(), cap)
        wall, cpu = time.perf_counter(), time.process_time()
        battle.add_unit(actor, core.Position(3, 3))
        elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertEqual(len(battle.units), 30)
        self.assertEqual(actor.current_mana, initial)
        self.assertEqual(actor.max_mana(), cap)
        self.assertLess(actor.current_mana, actor.max_mana())
        self.assertEqual(actor.gain_mana(cap + 1), cap - initial)
        self.assertEqual(actor.current_mana, cap)
        atomic_json(Path('trigger.json'), dict(actual_units=30, requested_units=30, wall_ms=elapsed[0],
                    cpu_ms=elapsed[1], action=f'正式进场当前魔为{initial}、上限{cap}，获得魔力后按上限截断'))
