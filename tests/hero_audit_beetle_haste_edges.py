"""R172 Shensu funding and the expiry of an unspent move bonus."""

from pathlib import Path

from hero_audit_mirror_common import MirrorCommonAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class BeetleHasteEdges(MirrorCommonAudit):
    def fresh_shensu_requires_full_mana_and_unused_speed_ends_with_its_turn(self):
        actor, enemy = create_hero('excel_r172', 1), create_hero('bard', 2)
        world = self.make_board([(actor, 5, 5), (enemy, 13, 10)], (actor, enemy))
        cast = self.skill(actor, 'shensu')
        skill = actor.get_skill('shensu')
        origin = actor.position
        self.assertEqual((world.current_turn_unit(), actor.normal_move_distance(), skill.uses_this_turn),
                         (actor, 3, 0))
        for mana in (0, 0.5):
            actor.current_mana = mana
            with self.assertRaisesRegex(core.ActionError, '魔力不足'):
                world.perform_action(cast)
            self.assertEqual((actor.current_mana, actor.position, actor.normal_move_distance(), skill.uses_this_turn),
                             (mana, origin, 3, 0))
        actor.current_mana = 1
        self.play(world, cast)
        self.assertEqual((actor.current_mana, actor.position, actor.normal_move_actions_used,
                          actor.normal_move_distance(), skill.uses_this_turn), (0, origin, 0, 6, 1))
        beyond = core.Position(9, 5)
        self.assertIn(beyond, world.reachable_positions(
            actor, max_distance=actor.remaining_normal_move_distance(world), use_movement_cost=True))
        self.play(world, dict(type='end_turn'))
        self.assertIs(world.current_turn_unit(), enemy)
        self.assertFalse(actor.has_status('神速'))
        self.assertEqual((actor.position, actor.normal_move_distance()), (origin, 3))
        self.advance(world, actor)
        with self.assertRaises(core.ActionError):
            world.perform_action(dict(type='move', unit_id=actor.unit_id, **beyond.to_dict()))
        allowed = core.Position(8, 5)
        self.play(world, dict(type='move', unit_id=actor.unit_id, **allowed.to_dict()))
        self.assertEqual((actor.position, actor.normal_move_distance(), actor.normal_move_actions_used), (allowed, 3, 1))
        atomic_json(Path('outcome.json'), dict(rejected_mana=[0, 0.5], paid_mana=1,
                    unused_boost_expired=True, next_turn_rejected=beyond.to_dict(), next_turn_landed=allowed.to_dict()))
