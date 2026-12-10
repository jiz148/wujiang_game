"""R153's ruling protects existing ordinary-move outlets beyond a traversable obstacle."""

from pathlib import Path
import random

from hero_audit_wall_ghost_maze import WallGhostMazeAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WallGhostPathAudit(WallGhostMazeAudit):
    start = core.Position(0, 0)
    middle = core.Position(1, 0)
    outlet = core.Position(2, 0)

    def corner(self, *, rock=False, occupied=False):
        seed = self.audit_spec['seed']
        random.seed(seed)
        battle = core.Battle(width=16, height=12)
        battle.chess_rng = random.Random(seed)
        battle.record_live_visual_events = False
        ghost = create_hero('excel_r153', 1)
        far_enemy = create_hero('bard', 2)
        battle.add_unit(ghost, self.start)
        battle.add_unit(far_enemy, core.Position(14, 10))
        blockers = []
        for cell in battle.neighbors(self.start):
            if cell == self.middle and not occupied:
                continue
            blocker = create_hero('bard', 2)
            blocker.cannot_move = True
            battle.add_unit(blocker, cell)
            blockers.append(blocker)
        floor = {self.start, self.middle, self.outlet, *(unit.position for unit in blockers)}
        battle.blocked_cells.update(
            (x, y) for x in range(4) for y in range(4) if core.Position(x, y) not in floor)
        if rock:
            battle.special_terrain_cells.add((self.middle.x, self.middle.y))
        battle.configure_turn_order([ghost.unit_id, far_enemy.unit_id])
        battle.start_battle()
        ghost.current_mana = 0
        self.assertEqual(ghost.normal_move_distance(), 3)
        self.assertFalse(battle.unit_passes_through_units(ghost))
        return battle, ghost, blockers

    def try_action(self, battle, action):
        try:
            battle.perform_action(action)
        except core.ActionError as exc:
            return dict(action=action, legal=False, reason=str(exc))
        self.settle(battle)
        return dict(action=action, legal=True)

    def maze_counts_real_outlets_beyond_no_stop_terrain(self):
        extras = [core.Position(x, y) for y in (6, 7, 8) for x in (5, 6, 7, 8)][:11]
        evidence = dict(decision='SEM-R153-01=A', seed=self.audit_spec['seed'])

        def save(label, row):
            evidence[label] = row
            atomic_json(Path('outcome.json'), evidence)

        def explicit(ghost, *cells):
            return dict(type='move', unit_id=ghost.unit_id, path=[cell.to_dict() for cell in cells])

        def take_cast(battle, ghost, near_cell):
            action = self.cast(ghost, [near_cell, *extras])
            maze = ghost.get_skill('wall_ghost_maze')
            self.assertIn(near_cell, maze.available_cells(battle, ghost))
            row = self.try_action(battle, action)
            row.update(walls=[wall.position.to_dict() for wall in self.walls(battle, ghost)],
                       mana=ghost.current_mana, uses_this_turn=maze.uses_this_turn)
            return row

        control, ghost, _ = self.corner(rock=True)
        no_stop = self.try_action(control, explicit(ghost, self.middle))
        real_outlet = self.try_action(control, explicit(ghost, self.middle, self.outlet))
        save('rock_open_control', dict(no_stop=no_stop, two_steps=real_outlet,
                                      position=ghost.position.to_dict(),
                                      ordinary_moves_used=ghost.normal_move_actions_used))
        self.assertFalse(no_stop['legal'])
        self.assertTrue(real_outlet['legal'])
        self.assertEqual((ghost.position, ghost.normal_move_actions_used), (self.outlet, 0))

        trapped, ghost, _ = self.corner(rock=True)
        blocked_cast = take_cast(trapped, ghost, self.outlet)
        outlet_after_cast = self.try_action(trapped, explicit(ghost, self.middle, self.outlet))
        save('rock_last_outlet', dict(cast=blocked_cast, followup=outlet_after_cast,
                                     position=ghost.position.to_dict()))

        pass_through, ghost, _ = self.corner()
        intermediate_cast = take_cast(pass_through, ghost, self.middle)
        stop_on_wall = self.try_action(pass_through, explicit(ghost, self.middle)) if intermediate_cast['legal'] else None
        cross_wall = self.try_action(pass_through, explicit(ghost, self.middle, self.outlet))
        save('new_wall_is_intermediate', dict(cast=intermediate_cast, stop=stop_on_wall, followup=cross_wall,
                                             position=ghost.position.to_dict(),
                                             ordinary_moves_used=ghost.normal_move_actions_used))

        bodies, ghost, blockers = self.corner(occupied=True)
        walk_far = dict(type='move', unit_id=ghost.unit_id, **self.outlet.to_dict())
        before = self.try_action(bodies, walk_far)
        no_existing_outlet = take_cast(bodies, ghost, self.outlet)
        save('immobile_body_ring', dict(blockers=[dict(unit=unit.unit_id, position=unit.position.to_dict(),
                                                     cannot_move=unit.cannot_move) for unit in blockers],
                                        before=before, cast=no_existing_outlet,
                                        position=ghost.position.to_dict()))

        self.assertFalse(blocked_cast['legal'], '不能封住越过石头后原有的唯一合法落点。')
        self.assertIn('出口', blocked_cast['reason'])
        self.assertEqual((blocked_cast['mana'], blocked_cast['uses_this_turn'], blocked_cast['walls']), (0, 0, []))
        self.assertTrue(outlet_after_cast['legal'])
        self.assertTrue(intermediate_cast['legal'], '新墙只是可穿越的中间格，不能当成封路。')
        self.assertCountEqual(intermediate_cast['walls'], [cell.to_dict() for cell in (self.middle, *extras)])
        self.assertEqual((intermediate_cast['mana'], intermediate_cast['uses_this_turn']), (0, 1))
        self.assertFalse(stop_on_wall['legal'])
        self.assertTrue(cross_wall['legal'])
        self.assertEqual(evidence['new_wall_is_intermediate']['position'], self.outlet.to_dict())
        self.assertEqual(evidence['new_wall_is_intermediate']['ordinary_moves_used'], 0)
        self.assertFalse(before['legal'])
        self.assertTrue(no_existing_outlet['legal'], '不能穿过普通阻挡单位，原来就没有出口的地块可以围。')
        self.assertEqual((no_existing_outlet['mana'], no_existing_outlet['uses_this_turn']), (0, 1))
        self.assertCountEqual(no_existing_outlet['walls'], [cell.to_dict() for cell in (self.outlet, *extras)])