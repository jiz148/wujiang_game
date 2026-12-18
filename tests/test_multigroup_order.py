"""Room initiative uses player-owned queues even when several seats are allies."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.heroes.registry import (
    RoomBattleEntry,
    create_hero,
    create_room_battle,
    room_turn_order,
    spawn_cells_for_anchor,
)


def entries(team, seat, *codes):
    return [RoomBattleEntry(code, team, seat) for code in codes]


def lineup(battle):
    return [battle.units[unit_id] for unit_id in battle.turn_order_unit_ids]


class MultigroupOrderTests(unittest.TestCase):
    def test_three_players_exhaust_their_own_queues_before_the_round_restarts(self):
        rosters = {
            4: entries(4, 2, "ellie", "dark_human"),
            1: entries(1, 3, "elite_soldier"),
            3: entries(3, 1, "ellie", "fire_funeral", "bard"),
        }
        for mode in ("classic", "random", "bp"):
            with self.subTest(mode=mode):
                battle = create_room_battle(entries_by_team=rosters, mode=mode)
                order = lineup(battle)
                self.assertEqual([unit.owner_seat_id for unit in order], [1, 3, 2, 1, 2, 1])
                self.assertEqual([unit.hero_code for unit in order], [
                    "bard", "elite_soldier", "dark_human", "fire_funeral", "ellie", "ellie",
                ])
                for unit in order:
                    self.assertIsNone(battle.winner)
                    self.assertEqual(battle.round_number, 1)
                    self.assertIs(battle.current_turn_unit(), unit)
                    self.assertEqual(battle.active_player, unit.player_id)
                    battle.perform_action({"type": "end_turn"})
                self.assertEqual(battle.round_number, 2)
                self.assertIs(battle.current_turn_unit(), order[0])

    def test_adjacent_allied_seats_each_get_one_slot_per_pass(self):
        red = entries(1, 1, "ellie", "bard") + entries(1, 3, "elite_soldier")
        blue = entries(2, 2, "ellie", "dark_human") + entries(2, 4, "ellie")
        for mode in ("classic", "random", "bp"):
            with self.subTest(mode=mode):
                order = lineup(create_room_battle(red, blue, mode=mode))
                self.assertEqual([unit.owner_seat_id for unit in order], [1, 3, 2, 4, 1, 2])
                self.assertEqual([unit.player_id for unit in order], [1, 1, 2, 2, 1, 2])

    def test_fast_bp_reverses_player_order_and_each_queue_before_interleaving(self):
        red = entries(1, 1, "ellie", "bard") + entries(1, 3, "elite_soldier")
        blue = entries(2, 2, "ellie", "dark_human") + entries(2, 4, "ellie")
        battle = create_room_battle(red, blue, mode="bp", special_mode_codes=("fast",))
        order = lineup(battle)
        self.assertEqual([unit.owner_seat_id for unit in order], [4, 2, 3, 1, 2, 1])
        self.assertEqual([unit.hero_code for unit in order], [
            "ellie", "ellie", "elite_soldier", "ellie", "dark_human", "bard",
        ])

    def test_tied_leads_roll_once_per_player_and_keep_that_order(self):
        teams = {}
        for team in (1, 2, 3):
            teams[team] = [create_hero("bard", team), create_hero("ellie", team)]
            for unit in teams[team]:
                unit.owner_seat_id = team
        with patch("wujiang.tactical.heroes.registry.random.random", side_effect=[0.4, 0.2, 0.8]):
            order = room_turn_order(teams)
        self.assertEqual([unit.owner_seat_id for unit in order], [3, 1, 2, 3, 1, 2])

    def test_sparse_team_ids_preserve_two_sided_layout_and_initiative(self):
        rosters = {4: entries(4, 1, "bard"), 2: entries(2, 3, "ellie", "dark_human")}
        battle = create_room_battle([], [], entries_by_team=rosters)
        order = lineup(battle)
        self.assertEqual([unit.player_id for unit in order], [4, 2, 2])
        self.assertEqual([unit.position.x for unit in order], [battle.width - 2, 1, 1])

    def test_two_seat_tie_keeps_the_existing_opener_draw_order(self):
        left, right = entries(1, 1, "bard"), entries(2, 2, "bard")
        with patch("wujiang.tactical.heroes.registry.random.random", side_effect=[0.2, 0.5, 0.9, 0.1]):
            battle = create_room_battle(left, right)
        self.assertEqual([unit.owner_seat_id for unit in lineup(battle)], [2, 1])

    def test_narrow_board_repositions_oversized_bodies_before_adding_them(self):
        for mode in ("classic", "random", "bp"):
            for teams in ((2, 4), (1, 2, 3, 4)):
                with self.subTest(mode=mode, teams=teams):
                    rosters = {i: entries(i, i, "excel_r101") for i in teams}
                    battle = create_room_battle(entries_by_team=rosters, mode=mode, board_width=6, board_height=6)
                    occupied = set()
                    for unit in lineup(battle):
                        cells = spawn_cells_for_anchor(unit, unit.position)
                        self.assertTrue(all(0 <= x < 6 and 0 <= y < 6 for x, y in cells))
                        self.assertTrue(occupied.isdisjoint(cells))
                        occupied.update(cells)
                    self.assertEqual(len(occupied), len(teams) * 9)

    def test_three_and_four_camps_are_spread_along_the_edges(self):
        for count in (3, 4):
            for width, height in ((12, 8), (8, 12)):
                with self.subTest(count=count, width=width, height=height):
                    rosters = {i: entries(i, i, "bard") for i in range(1, count + 1)}
                    battle = create_room_battle(entries_by_team=rosters, board_width=width, board_height=height)
                    positions = [unit.position for unit in lineup(battle)]
                    for i, pos in enumerate(positions):
                        self.assertTrue(pos.x in (0, width - 1) or pos.y in (0, height - 1))
                        for other in positions[:i]:
                            self.assertGreaterEqual(max(abs(pos.x - other.x), abs(pos.y - other.y)), 7)

    def test_random_mode_shuffles_homes_independently_of_the_player_order(self):
        rosters = {i: entries(i, i, code) for i, code in enumerate(("bard", "elite_soldier", "ellie"), 1)}
        with patch("wujiang.tactical.heroes.registry.random.shuffle", side_effect=lambda homes: homes.reverse()), \
                patch("wujiang.tactical.heroes.registry.random.uniform", return_value=0):
            battle = create_room_battle(entries_by_team=rosters, mode="random")
        first, _, last = lineup(battle)
        self.assertEqual(first.owner_seat_id, 1)
        self.assertEqual(first.position.y, battle.height - 1)
        self.assertEqual((last.position.x, last.position.y), (0, 0))

    def test_full_bp_rosters_reserve_all_cells_including_entry_mounts(self):
        for teams in ((1, 1, 2, 2), (1, 2, 3, 3), (1, 2, 3, 4)):
            with self.subTest(teams=teams):
                rosters = {}
                for seat, team in enumerate(teams, 1):
                    rosters.setdefault(team, []).extend(entries(
                        team, seat, "excel_r032", "excel_r052", "bard", "dark_human", "ellie",
                    ))
                battle = create_room_battle(entries_by_team=rosters, mode="bp", board_width=16, board_height=11)
                order = lineup(battle)
                self.assertEqual(len(order), 20)
                occupied = set()
                for unit in order:
                    cells = spawn_cells_for_anchor(unit, unit.position)
                    self.assertTrue(all(0 <= x < 16 and 0 <= y < 11 for x, y in cells))
                    self.assertTrue(occupied.isdisjoint(cells))
                    occupied.update(cells)
                self.assertEqual(len(occupied), 36)
                for i in range(0, 20, 4):
                    self.assertEqual({unit.owner_seat_id for unit in order[i:i + 4]}, {1, 2, 3, 4})

    def test_invalid_team_or_impossible_footprint_is_rejected(self):
        for rosters in (
            {1: entries(1, 1, "bard"), 2: []},
            {1: entries(1, 1, "bard"), 5: entries(5, 2, "ellie")},
            {1: entries(1, 1, "bard"), 4: entries(3, 2, "ellie")},
            {i: entries(i, i, "excel_r052") for i in (1, 2, 3)},
        ):
            with self.subTest(teams=list(rosters)), self.assertRaises(ValueError):
                create_room_battle(entries_by_team=rosters, board_width=3, board_height=3)


if __name__ == "__main__":
    unittest.main()
