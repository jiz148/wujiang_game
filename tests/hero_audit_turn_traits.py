"""A real turn transition with a depleted focus hero and 29 neutral background fighters."""
import math
from pathlib import Path
import time
import unittest

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json
from wujiang.tools.ai_stress_fixtures import entry_position_allowed


class Recovery(unittest.TestCase):
    def turn(self):
        spec = self.audit_spec
        battle = Battle(width=24, height=24)
        actor = create_hero(spec['hero'], 1)
        actors = [actor] + [create_hero('elite_soldier', 2 if i % 2 else 1) for i in range(1, spec['units'])]
        cells = [Position(x, y) for y in range(2, 22, 3) for x in range(2, 22, 3)]
        for unit in actors:
            position = next((cell for cell in cells if entry_position_allowed(battle, unit, cell)), None)
            if position is None:
                self.skipTest('背景战士未全部找到合法入场位置')
            battle.add_unit(unit, position)
        stationary = spec['trait_name'].startswith('原地')
        order = actors if stationary else [actors[1], actor, *actors[2:]]
        battle.configure_turn_order([u.unit_id for u in order])
        battle.start_battle()
        if battle.current_turn_unit() is not order[0]:
            self.skipTest('武将特性改写了预设的首动次序')
        hp_case = spec['trait_name'] in ('原地回血', '自然回血', '原地回复', '自然回复')
        mana_case = spec['trait_name'] in ('原地回魔', '自然回魔', '原地回复', '自然回复')
        if hp_case and not math.isfinite(actor.max_health) or mana_case and not math.isfinite(actor.max_mana()):
            self.skipTest('无限资源需要专用对照')
        if hp_case:
            actor.current_hp = actor.max_health - .5
        if mana_case:
            actor.current_mana = max(0, actor.max_mana() - 2)
        before = [actor.current_hp, actor.current_mana]
        if hp_case and before[0] <= 0 or mana_case and before[1] >= actor.max_mana():
            self.skipTest('初始值无法提供可观察的恢复机会')
        wall, cpu = time.perf_counter(), time.process_time()
        battle.perform_action({'type': 'end_turn'})
        sample = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
        after = [actor.current_hp, actor.current_mana]
        def readable(values):
            return [v if math.isfinite(v) else '无限' for v in values]
        atomic_json(Path('trigger.json'), dict(requested_units=spec['units'], actual_units=len(battle.units),
                    action={'type': 'end_turn'}, target=actor.unit_id, before=readable(before), after=readable(after),
                    selection='轮次交接自动触发', samples_wall_cpu_ms=[sample]))
        self.assertEqual(battle.current_turn_unit(), order[1])
        if hp_case:
            self.assertAlmostEqual(after[0], min(actor.max_health, before[0] + .25))
        if mana_case:
            self.assertAlmostEqual(after[1], min(actor.max_mana(), before[1] + 1))
