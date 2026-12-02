"""Produce a real point-funded 30-unit opportunity for Xilai's costly skills."""
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero


class XilaiPoints(Factory):
    def funded_turn(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=14, height=14)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        actor, enemy = create_hero('excel_r073', 1), create_hero('elite_soldier', 2)
        battle.add_unit(actor, core.Position(4, 4))
        battle.add_unit(enemy, core.Position(5, 4))
        for i in range(28):
            unit = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(unit, core.Position(1 + i % 10, 10 + i // 10))
        battle.configure_turn_order([actor.unit_id, *(u.unit_id for u in battle.all_units() if u is not actor)])
        battle.start_battle()
        self.assertEqual(actor.mana_points, 0)
        battle.perform_action(dict(type='skill', unit_id=actor.unit_id, skill_code='kings_way'))
        self.settle(battle)
        self.assertEqual(actor.mana_points, 8)
        self.assertFalse(actor.get_skill('kings_way').can_use(battle, actor)[0])
        for code in ('great_strength', 'anger', 'twin_chamber_dragon'):
            self.assertTrue(actor.get_skill(code).can_use(battle, actor)[0])
        self.save_board(battle, actor, '正式发动王道后有八点，相邻敌将与合法召唤空位并存')
