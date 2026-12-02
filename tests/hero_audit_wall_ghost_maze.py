"""R153 maze placement, payment, and live board tests."""

from pathlib import Path

from hero_audit_gold_horn import GoldHornAudit
from hero_audit_great_god_choices import GreatGodChoices
from wujiang.tactical.engine import core
from wujiang.tactical.heroes import base
from wujiang.tactical.heroes.mechanics.frost_weather import FrostWeatherEffect
from wujiang.tactical.heroes.poison_king import PoisonKingLeech
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.wall_ghost import MazeWall
from wujiang.tools.ai_stress import atomic_json


class WallGhostMazeAudit(GoldHornAudit):
    compare = GreatGodChoices.compare

    def open_board(self):
        actor, enemy = create_hero('excel_r153', 1), create_hero('bard', 2)
        battle = self.make_board([(actor, 5, 5), (enemy, 10, 7)], (actor, enemy))
        return battle, actor, enemy

    @staticmethod
    def cast(actor, cells):
        return {'type': 'skill', 'unit_id': actor.unit_id, 'skill_code': 'wall_ghost_maze',
                'cells': [cell.to_dict() for cell in cells]}

    @staticmethod
    def row_cells(y):
        return [core.Position(x, y) for x in (*range(11), 13)]

    @staticmethod
    def walls(battle, actor):
        return [unit for unit in battle.all_units() if isinstance(unit, MazeWall) and unit.summoner_id == actor.unit_id]

    def twelve_walls_free_then_paid(self):
        battle, actor, enemy = self.open_board()
        actor.current_mana = 0
        first_cells = self.row_cells(1)
        for bad_cells in (first_cells[:-1], [*first_cells[:-1], first_cells[0]],
                          [*first_cells[:-1], core.Position(14, 1)], [*first_cells[:-1], enemy.position]):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.cast(actor, bad_cells))
        self.assertEqual((actor.current_mana, self.walls(battle, actor)), (0, []))

        battle.perform_action(self.cast(actor, first_cells))
        self.settle(battle)
        first = self.walls(battle, actor)
        self.assertEqual({unit.position for unit in first}, set(first_cells))
        self.assertEqual(actor.current_mana, 0)
        self.assertTrue(all(unit.is_terrain and unit.is_summon and unit.player_id == actor.player_id for unit in first))
        self.assertTrue(all((unit.stat('attack'), unit.stat('defense'), unit.stat('speed')) == (0, 7, 0) for unit in first))
        self.assertTrue(all(not unit.can_take_turn_actions(battle) for unit in first))
        self.assertFalse(battle.can_place_unit(enemy, first[0].position, ignore=enemy, mover=enemy))

        second = self.cast(actor, self.row_cells(0))
        with self.assertRaises(core.ActionError):
            battle.perform_action(second)
        self.assertEqual((actor.current_mana, len(self.walls(battle, actor))), (0, 12))
        actor.current_mana = 2
        for index, followup in enumerate((second, self.cast(actor, self.row_cells(2))), start=1):
            battle.perform_action(followup)
            self.settle(battle)
            self.assertEqual((actor.current_mana, len(self.walls(battle, actor))), (2 - index, 12 * (index + 1)))
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.advance(battle, actor)
        self.assertEqual(actor.current_mana, 0)
        battle.perform_action(self.cast(actor, self.row_cells(3)))
        self.settle(battle)
        self.assertEqual((actor.current_mana, len(self.walls(battle, actor))), (0, 48))

    def free_maze_uses_legal_layout(self):
        battle, actor, enemy = self.open_board()
        actor.current_mana = 0
        actor.normal_move_actions_used = actor.normal_move_actions_per_turn()
        actor.get_skill('wall_ghost_form').uses_this_battle = 1
        choice = self.cast(actor, self.row_cells(1))
        opening = {unit.unit_id for unit in battle.all_units() if self.ordinary_exits(battle, unit, set())}

        def play(board, action):
            source = board.get_unit(actor.unit_id)
            board.perform_action(action)
            self.settle(board)
            walls = self.walls(board, source)
            self.assertEqual(len(walls), 12)
            self.assertEqual({unit.position for unit in walls}, {core.Position(**cell) for cell in action['cells']})
            self.assertEqual(source.current_mana, 0)
            self.assertTrue(all(self.ordinary_exits(board, board.get_unit(unit_id), set()) for unit_id in opening))
            return dict(walls=len(walls), mana=source.current_mana, baseline_open_units=len(opening))

        self.compare(battle, actor, '已用普通移动，零魔且变身已用，免费迷宫可以改变对方路径', choice, play)

    @staticmethod
    def ordinary_exits(battle, unit, new_walls):
        return [cell for cell in battle.neighbors(unit.position)
                if battle.terrain_step_allowed(unit, unit.position, cell)
                and battle.can_place_unit(unit, cell, ignore=unit, mover=unit)
                and all(body not in new_walls for body in battle.unit_cells_at(unit, cell))]

    def empty_region_and_unit_exit_controls(self):
        battle, actor, enemy = self.open_board()
        actor.current_mana = 1
        occupied_ring = set(battle.neighbors(enemy.position))
        empty_center = core.Position(11, 3)
        empty_ring = set(battle.neighbors(empty_center))
        extras = [core.Position(x, 0) for x in range(4)]

        def reject(cells):
            with self.assertRaises(core.ActionError):
                battle.perform_action(self.cast(actor, sorted(cells | set(extras), key=lambda c: (c.y, c.x))))

        self.assertTrue(self.ordinary_exits(battle, enemy, set()))
        self.assertFalse(self.ordinary_exits(battle, enemy, occupied_ring | set(extras)))
        reject(occupied_ring)
        self.assertFalse(battle.units_at(empty_center))
        current_units = [unit for unit in battle.all_units() if self.ordinary_exits(battle, unit, set())]
        self.assertTrue(all(self.ordinary_exits(battle, unit, empty_ring | set(extras)) for unit in current_units))
        reject(empty_ring)
        self.assertEqual((actor.current_mana, self.walls(battle, actor)), (1, []))
        battle.perform_action(self.cast(actor, self.row_cells(1)))
        self.settle(battle)
        reject(empty_ring)
        self.assertEqual((actor.current_mana, len(self.walls(battle, actor))), (1, 12))
        atomic_json(Path('outcome.json'), dict(occupied_ring_rejected=True, empty_ring_rejected=True,
                    remaining_exit_units=len(current_units), paid_attempt_rejected=True))

    def wall_break_and_attach_guard(self):
        actor, attacker = create_hero('excel_r153', 1), create_hero('bard', 2)
        leech = PoisonKingLeech(2)
        battle = self.make_board([(actor, 5, 5), (attacker, 9, 2), (leech, 8, 2)], (actor, attacker))
        actor.current_mana = 0
        cells = self.row_cells(1)
        battle.perform_action(self.cast(actor, cells))
        self.settle(battle)
        wall = next(unit for unit in self.walls(battle, actor) if unit.position == core.Position(9, 1))
        attachable = leech.get_skill('leech_attach').targets(battle, leech)
        self.assertIn(attacker, attachable)
        self.assertNotIn(wall, attachable)
        battle.perform_action({'type': 'end_turn'})
        self.settle(battle)
        self.assertIs(battle.current_turn_unit(), attacker)
        attacker.base_stats.attack = 40
        battle.perform_action({'type': 'attack', 'unit_id': attacker.unit_id, 'target_unit_id': wall.unit_id})
        self.settle(battle)
        self.assertFalse(wall.alive)
        self.assertNotIn(wall.unit_id, battle.units)
        self.assertEqual(len(self.walls(battle, actor)), 11)

    def preview_keeps_unit_ids(self):
        battle, actor, _ = self.open_board()
        before = (base._unit_counter.peek(), tuple(unit.unit_id for unit in battle.all_units()))
        action = next(item for item in battle.action_snapshot_for(actor)['actions'] if item.get('code') == 'wall_ghost_maze')
        self.assertEqual(action['preview']['selection']['required_cells'], 12)
        self.assertEqual((base._unit_counter.peek(), tuple(unit.unit_id for unit in battle.all_units())), before)

    def frost_modifies_printed_cost(self):
        battle, actor, enemy = self.open_board()
        frost = FrostWeatherEffect()
        battle.add_field_effect(frost, source=enemy)
        self.assertTrue(battle.weather_effect_applies(frost, actor))
        actor.current_mana = 0
        first = self.cast(actor, self.row_cells(1))
        with self.assertRaises(core.ActionError):
            battle.perform_action(first)
        self.assertEqual(self.walls(battle, actor), [])
        actor.current_mana = 1
        battle.perform_action(first)
        self.settle(battle)
        self.assertEqual((actor.current_mana, len(self.walls(battle, actor))), (0, 12))
        actor.current_mana = 1
        second = self.cast(actor, self.row_cells(2))
        with self.assertRaises(core.ActionError):
            battle.perform_action(second)
        self.assertEqual((actor.current_mana, len(self.walls(battle, actor))), (1, 12))
        actor.current_mana = 2
        battle.perform_action(second)
        self.settle(battle)
        self.assertEqual((actor.current_mana, len(self.walls(battle, actor))), (0, 24))
