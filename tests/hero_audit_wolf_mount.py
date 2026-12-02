"""Compare manual riding and unrestricted standard AI on a board with a live wolf."""
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai
from wujiang.tools import ai_stress_state as snapshots


class WolfMount(Factory):
    def choice(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=20, height=20)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        king, enemy = create_hero('excel_r068', 1), create_hero('elite_soldier', 2)
        battle.add_unit(king, core.Position(5, 5))
        battle.add_unit(enemy, core.Position(9, 5))
        for i in range(27):
            extra = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(extra, core.Position(1 + i % 14, 14 + i // 14))
        battle.configure_turn_order([king.unit_id, *(u.unit_id for u in battle.all_units() if u is not king)])
        battle.start_battle()
        position = core.Position(6, 5)
        battle.perform_action(dict(type='skill', unit_id=king.unit_id, skill_code='summon_wolf', **position.to_dict()))
        self.settle(battle)
        wolf = next(u for u in battle.all_units() if u.hero_code == 'summoned_wolf_r068')
        self.assertEqual(wolf.position, position)
        self.assertIsNone(battle.mounted_unit_for(king))
        self.save_board(battle, king, '标准 AI 正常选择行动时，狼一格可达，敌方精兵距离四格')
        raw = snapshots.dumps(battle)
        rng = random.getstate()
        ids = core._id_counter.peek(), base._unit_counter.peek()
        battle.perform_action(dict(type='move', unit_id=king.unit_id, **position.to_dict()))
        self.settle(battle)
        self.assertIs(battle.mounted_unit_for(king), wolf)

        battle = snapshots.loads(raw)
        random.setstate(rng)
        with core._id_counter._lock, base._unit_counter._lock:
            core._id_counter._next_value, base._unit_counter._next_value = ids
        actor = battle.get_unit(king.unit_id)
        for _ in range(4):
            action, _ = ai.choose_turn_bundle_action(battle, list(battle.current_turn_bundle_units()), 'standard')
            print('标准 AI', action, flush=True)
            battle.perform_action(action)
            self.settle(battle)
            if battle.mounted_unit_for(actor) is not None or action['type'] == 'end_turn':
                break
        self.assertIs(battle.mounted_unit_for(actor), battle.get_unit(wolf.unit_id))
        self.assertIs(battle.rider_for(battle.get_unit(wolf.unit_id)), actor)
