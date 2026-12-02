"""R036's natural recovery and sanctuary supply stack at the same real handoff."""
from pathlib import Path
import time
import unittest

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class SanctuaryRecovery(unittest.TestCase):
    def handoff(self, excluded):
        battle = Battle(width=24, height=24)
        actor = create_hero('excel_r036', 1)
        actor.traits[:] = [t for t in actor.traits if type(t).__name__ not in excluded]
        units = [actor, *(create_hero('elite_soldier', 1 if i % 2 == 0 else 2)
                          for i in range(1, 30))]
        for i, unit in enumerate(units):
            battle.add_unit(unit, Position(2 + 3 * (i % 6), 2 + 3 * (i // 6)))
        battle.configure_turn_order([units[1].unit_id, actor.unit_id, *[u.unit_id for u in units[2:]]])
        battle.start_battle()
        self.assertIs(battle.current_turn_unit(), units[1])
        actor.current_hp, actor.current_mana = .25, 1
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action({'type': 'end_turn'})
        elapsed = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        self.assertIs(battle.current_turn_unit(), actor)
        return [actor.current_hp, actor.current_mana], elapsed, len(battle.units)

    def compare(self):
        natural_only, _, _ = self.handoff({'SkySanctuaryAuraTrait'})
        sanctuary_only, _, _ = self.handoff({'NaturalHealTrait', 'NaturalManaRecoveryTrait'})
        combined, sample, count = self.handoff(set())
        atomic_json(Path('trigger.json'), dict(requested_units=30, actual_units=count, before=[.25, 1],
                    after=combined, natural_only=natural_only, sanctuary_only=sanctuary_only,
                    verified_components=['NaturalHealTrait', 'NaturalManaRecoveryTrait', 'SkySanctuaryAuraTrait'],
                    action={'type': 'end_turn'}, selection='制裁者同一轮初的合计，两个去除来源的对照局不计样本',
                    samples_wall_cpu_ms=[sample]))
        self.assertEqual(natural_only, [.5, 2])
        self.assertEqual(sanctuary_only, [.5, 2])
        self.assertEqual(combined, [.75, 3])
        self.assertEqual(count, 30)
