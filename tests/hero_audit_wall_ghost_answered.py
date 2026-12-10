"""R153 迷宫按 SEM-R153-01 答复保护在场单位的正常移动出口。"""

from pathlib import Path

from hero_audit_wall_ghost_maze import WallGhostMazeAudit
from wujiang.tactical.engine import core
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tools.ai_stress import atomic_json


class WallGhostAnsweredAudit(WallGhostMazeAudit):
    def maze_allows_empty_rings_and_preserves_existing_unit_exits(self):
        battle, actor, enemy = self.open_board()
        maze = actor.get_skill('wall_ghost_maze')
        occupied_ring = set(battle.neighbors(enemy.position))
        prior_walls = set()
        evidence = []
        phases = ((core.Position(11, 3), range(4), 0), (core.Position(3, 8), range(4, 8), 1))

        for empty_center, extra_columns, cost in phases:
            extras = {core.Position(x, 0) for x in extra_columns}
            empty_ring = set(battle.neighbors(empty_center))
            rejected_cells = occupied_ring | extras
            accepted_cells = empty_ring | extras
            self.assertEqual((len(rejected_cells), len(accepted_cells)), (12, 12))
            self.assertLessEqual(rejected_cells | accepted_cells, set(maze.available_cells(battle, actor)))
            self.assertFalse(battle.units_at(empty_center))

            movable = [unit for unit in battle.all_units() if not getattr(unit, 'is_terrain', False)
                       and self.ordinary_exits(battle, unit, set())]
            self.assertIn(enemy, movable)
            self.assertFalse(self.ordinary_exits(battle, enemy, rejected_cells))
            self.assertTrue(all(self.ordinary_exits(battle, unit, accepted_cells) for unit in movable))

            actor.current_mana = 1
            before_uses = maze.uses_this_turn
            blocked = self.cast(actor, sorted(rejected_cells, key=lambda cell: (cell.y, cell.x)))
            with self.assertRaisesRegex(core.ActionError, '出口') as rejection:
                battle.perform_action(blocked)
            self.assertEqual((actor.current_mana, maze.uses_this_turn), (1, before_uses))
            self.assertEqual({unit.position for unit in self.walls(battle, actor)}, prior_walls)

            actor.current_mana = cost
            allowed = self.cast(actor, sorted(accepted_cells, key=lambda cell: (cell.y, cell.x)))
            battle.perform_action(allowed)
            self.settle(battle)
            prior_walls.update(accepted_cells)
            self.assertEqual({unit.position for unit in self.walls(battle, actor)}, prior_walls)
            self.assertEqual((actor.current_mana, maze.uses_this_turn), (0, before_uses + 1))
            self.assertFalse(battle.units_at(empty_center))
            self.assertTrue(all(self.ordinary_exits(battle, unit, set()) for unit in movable))
            evidence.append(dict(cost=cost, center=empty_center.to_dict(), movable=len(movable),
                                 accepted=allowed, rejected=blocked, reason=str(rejection.exception),
                                 walls=len(prior_walls), mana=actor.current_mana))

        atomic_json(Path('outcome.json'), {'decision': 'SEM-R153-01', 'phases': evidence})

    def maze_keeps_last_exit_for_a_large_unit(self):
        battle = core.Battle(width=16, height=12)
        actor, factory = create_hero('excel_r153', 1), create_hero('excel_r222', 2)
        original, exit_anchor = core.Position(9, 5), core.Position(10, 5)
        battle.add_unit(actor, core.Position(5, 5))
        battle.add_unit(factory, original)
        battle.configure_turn_order([actor.unit_id, factory.unit_id])
        battle.start_battle()
        maze = actor.get_skill('wall_ghost_maze')
        open_cells = set(battle.unit_cells(factory)) | set(battle.unit_cells_at(factory, exit_anchor))
        battle.blocked_cells.update((x, y) for x in range(8, 12) for y in range(4, 8)
                                    if core.Position(x, y) not in open_cells)
        self.assertEqual(maze._exits(battle, factory), [exit_anchor])
        partly_blocks_exit = core.Position(11, 6)
        self.assertIn(partly_blocks_exit, battle.unit_cells_at(factory, exit_anchor))
        self.assertNotEqual(partly_blocks_exit, exit_anchor)
        row = [core.Position(x, 0) for x in range(11)]
        with self.assertRaisesRegex(core.ActionError, '出口'):
            battle.perform_action(self.cast(actor, [*row, partly_blocks_exit]))
        self.assertEqual((maze.uses_this_turn, self.walls(battle, actor)), (0, []))
        safe = [*row, core.Position(12, 7)]
        battle.perform_action(self.cast(actor, safe))
        self.settle(battle)
        self.assertEqual({wall.position for wall in self.walls(battle, actor)}, set(safe))
        self.advance(battle, factory)
        battle.perform_action(dict(type='move', unit_id=factory.unit_id, **exit_anchor.to_dict()))
        self.settle(battle)
        self.assertEqual(factory.position, exit_anchor)
        self.assertEqual(len(battle.unit_cells(factory)), 4)
