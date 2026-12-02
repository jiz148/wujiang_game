"""R146 purification targeting through the formal battle actions."""

from hero_audit_repair_factory import Factory
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.common import FlyingTrait
from wujiang.tactical.heroes.registry import create_hero


class PurificationTargets(Factory):
    def allied_target_and_range(self):
        battle = core.Battle(width=12, height=12)
        mage = create_hero('excel_r146', 1)
        ally = create_hero('elite_soldier', 1)
        distant_ally = create_hero('elite_soldier', 1)
        enemy = create_hero('excel_r031', 2)
        for unit, position in ((mage, (3, 3)), (ally, (5, 3)),
                               (distant_ally, (8, 3)), (enemy, (3, 5))):
            battle.add_unit(unit, core.Position(*position))
        battle.configure_turn_order([unit.unit_id for unit in (mage, enemy, ally, distant_ally)])
        battle.start_battle()
        mage.current_mana = 2
        cast = {'type': 'skill', 'unit_id': mage.unit_id, 'skill_code': 'miracle_purification'}
        for target in (mage, distant_ally):
            with self.assertRaises(core.ActionError):
                battle.perform_action(cast | {'target_unit_id': target.unit_id})
        self.assertEqual(mage.current_mana, 2)
        self.assertTrue(ally.traits)
        battle.perform_action(cast | {'target_unit_id': ally.unit_id})
        self.settle(battle)
        self.assertEqual([type(trait) for trait in ally.traits], [FlyingTrait])
        self.assertEqual(mage.current_mana, 1)
