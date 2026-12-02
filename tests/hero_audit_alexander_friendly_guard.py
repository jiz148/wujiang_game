"""A real allied swap obeys Alexander's non-damage immunity."""

from pathlib import Path

from hero_audit_alexander_traits import AlexanderTraitsAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class AlexanderFriendlyGuard(AlexanderTraitsAudit):
    def a_friendly_willow_exchange_moves_the_control_but_cannot_move_alexander(self):
        actor, source, witness, enemy = (create_hero(code, side) for code, side in (
            ('excel_r194', 1), ('excel_r304', 1), ('bard', 1), ('bard', 2)))
        world = self.make_board([(actor, 5, 5), (source, 5, 3), (witness, 3, 3), (enemy, 10, 4)],
                                (source, actor, enemy, witness))
        exchange = source.get_skill('exchange')
        guard = self.skill(source, 'exchange', target_unit_id=actor.unit_id)
        control = self.skill(source, 'exchange', target_unit_id=witness.unit_id)
        self.assertTrue(world.unit_target_in_range_and_line(source, actor, source.targeting_range()))
        self.assertTrue(world.unit_target_in_range_and_line(source, witness, source.targeting_range()))
        base = self.stats(actor)
        with self.assertRaises(core.ActionError):
            world.perform_action(guard)
        self.assertEqual((source.position, exchange.uses_this_battle, self.stats(actor)),
                         (core.Position(5, 3), 0, base))
        self.play(world, control)
        self.assertEqual((source.position, witness.position, exchange.uses_this_battle),
                         (core.Position(3, 3), core.Position(5, 3), 1))
        self.assertEqual(self.stats(actor), base)
        atomic_json(Path('outcome.json'), dict(blocked=guard, accepted=control, protected=base,
                    source_after=source.position.to_dict(), rejected_use_unspent=True))
