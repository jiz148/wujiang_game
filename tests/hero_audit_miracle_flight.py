"""Flight recipients across the real 6×6 declaration window."""

from pathlib import Path
import random

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class MiracleFlightAudit(Factory):
    def declared_recipients(self):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=16)
        battle.fast_ai_simulation = True
        battle.record_live_visual_events = False
        battle.chess_rng = random.Random(seed)
        mage = create_hero('excel_r146', 1)
        hisoka = create_hero('excel_r156', 2)
        leaves, enters, ally = (create_hero('elite_soldier', side) for side in (1, 2, 1))
        for unit, cell in ((mage, core.Position(4, 4)), (hisoka, core.Position(5, 7)),
                           (leaves, core.Position(8, 4)), (enters, core.Position(9, 3)),
                           (ally, core.Position(6, 6))):
            battle.add_unit(unit, cell)
        for i in range(25):
            background = create_hero('elite_soldier', 1 if i % 2 else 2)
            battle.add_unit(background, core.Position(1 + i % 12, 12 + i // 12))
        battle.configure_turn_order([mage.unit_id, hisoka.unit_id])
        battle.start_battle()
        original = {unit.unit_id: set(type(trait) for trait in unit.traits)
                    for unit in (mage, hisoka, leaves, enters, ally)}
        skill = mage.get_skill('flying_king_magic')
        area = {core.Position(x, y) for x in range(3, 9) for y in range(3, 9)}
        cells = next(cells for cells in skill.patterns(battle, mage) if set(cells) == area)
        payload = dict(type='skill', unit_id=mage.unit_id, skill_code=skill.code,
                       cells=[cell.to_dict() for cell in cells])
        self.save_board(battle, mage, '实际30单位。6×6原区覆盖我方三人和对方西索')
        battle.perform_action(payload)
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual(battle.pending_chain.current_unit_id(), hisoka.unit_id)
        self.assertEqual(set(battle.pending_chain.queued_action.target_unit_ids),
                         {mage.unit_id, hisoka.unit_id, leaves.unit_id, ally.unit_id})
        battle.move_unit(leaves, core.Position(9, 4), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.move_unit(enters, core.Position(8, 3), via_skill=True, forced=True, triggered_by_reaction=True)
        battle.perform_action(dict(type='chain_react', unit_id=hisoka.unit_id,
                                   action_code='hisoka_reactive_move', x=5, y=8))
        self.settle(battle)
        self.assertEqual(hisoka.position, core.Position(5, 8))
        results = {unit.unit_id: sorted(type(trait).__name__ for trait in unit.traits)
                   for unit in (mage, hisoka, leaves, enters, ally)}
        atomic_json(Path('outcome.json'), results)
        for unit in (mage, hisoka, ally):
            self.assertEqual(set(type(trait) for trait in unit.traits), original[unit.unit_id] | {FlyingTrait})
        for unit in (leaves, enters):
            self.assertEqual(set(type(trait) for trait in unit.traits), original[unit.unit_id])
        self.assertEqual(skill.uses_this_battle, 1)
