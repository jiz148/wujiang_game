from __future__ import annotations

import sys
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.platform.match_history import MatchHistoryStore
from wujiang.tactical.rooms.autochess import (
    AutoChessState, ChessMatch, ChessPiece, _footprint, hero_catalog,
)
from wujiang.tactical.rooms.autochess_ai import ChessPreparationPlanner


class AutoChessPreparationAITests(unittest.TestCase):
    def test_preparation_spends_legally_and_fields_an_army(self):
        for seed in range(8):
            with self.subTest(seed=seed):
                chess = AutoChessState(4, seed=seed)
                chess.start()
                chess._ai_prepare(1)
                player = chess.players[1]
                self.assertTrue(player.ready)
                self.assertGreater(len(player.fielded()), 0)
                self.assertGreaterEqual(player.gold, 0)
                self.assertLessEqual(len(player.pieces) - len(player.fielded()), chess.config.bench_capacity)
                self.assertLessEqual(chess._budget_used(player), chess.config.level_budgets[player.level - 1])
                occupied = set()
                for piece in player.fielded():
                    for dx, dy in _footprint(piece.code):
                        cell = piece.x + dx, piece.y + dy
                        self.assertNotIn(cell, occupied)
                        self.assertTrue(0 <= cell[0] < chess.config.deployment_width)
                        self.assertTrue(0 <= cell[1] < chess.config.board_height)
                        occupied.add(cell)

    def test_full_bench_can_sell_before_buying_a_better_hero(self):
        chess = AutoChessState(4, seed=17)
        chess.start()
        player = chess.players[1]
        player.gold = 1
        player.shop = ["best", None, None, None, None]
        player.pieces = [ChessPiece(str(i), "weak") for i in range(8)]
        planner = ChessPreparationPlanner(chess, 1)
        planner.catalog = {
            "weak": {"level": 1, "role": "剑士", "attribute": "火", "race": "人",
                     "stats": {"attack": 0, "defense": 0, "speed": 0, "attack_range": 0, "mana": 0}},
            "best": {"level": 1, "role": "法师", "attribute": "水", "race": "龙",
                     "stats": {"attack": 10, "defense": 10, "speed": 10, "attack_range": 5, "mana": 10}},
        }
        self.assertEqual(planner.next_economy_action(allow_reroll=False)[0], "sell_buy")

    def test_equipment_prefers_its_matching_role(self):
        chess = AutoChessState(4, seed=11)
        chess.start()
        catalog = hero_catalog()
        sword = next(code for code, item in catalog.items() if item["role"] == "剑士")
        other = next(code for code, item in catalog.items() if item["role"] != "剑士")
        pieces = [ChessPiece("sword", sword), ChessPiece("other", other)]
        planner = ChessPreparationPlanner(chess, 1)
        assignments = planner.equipment_plan(pieces, ["锈剑"])
        self.assertEqual(assignments["sword"], ["锈剑"])
        self.assertEqual(assignments["other"], [])

    def test_multicell_formation_is_legal_on_both_sides(self):
        chess = AutoChessState(4, seed=4)
        chess.start()
        for seat_id in (1, 2):
            player = chess.players[seat_id]
            player.gold = 0
            player.shop = [None] * 5
            player.pieces = [ChessPiece(f"large-{seat_id}", "rock_god")]
            chess._ai_prepare(seat_id)
            piece = player.fielded()[0]
            side = 1 if seat_id == 1 else 2
            anchor = chess._battle_position(piece, side)
            self.assertTrue(all(0 <= anchor.x + dx < chess.config.board_width and
                                0 <= anchor.y + dy < chess.config.board_height
                                for dx, dy in _footprint(piece.code)))

    def test_hypothetical_reroll_does_not_draw_a_shop(self):
        chess = AutoChessState(4, seed=5)
        chess.start()
        player = chess.players[1]
        player.gold = 25
        player.pieces = [ChessPiece("one", player.shop[0], x=3, y=3)]
        planner = ChessPreparationPlanner(chess, 1)
        with patch.object(chess, "_draw_shop", side_effect=AssertionError("drew a hypothetical shop")):
            planner.next_economy_action(allow_reroll=True)

    def test_rich_army_draws_and_equips_one_real_item(self):
        chess = AutoChessState(4, seed=7)
        chess.start()
        player = chess.players[1]
        player.level = 8
        player.gold = 70
        player.shop = [None] * 5
        player.pieces = [ChessPiece("front", "ellie", x=3, y=4)]
        chess._ai_prepare(1)
        self.assertEqual(player.equipment_drawn_round, chess.round_number)
        self.assertEqual(len(player.equipment_inventory) + sum(len(piece.equipment) for piece in player.pieces), 1)

    def test_chess_observations_are_idempotent_and_stage_aware(self):
        with tempfile.TemporaryDirectory() as directory:
            store = MatchHistoryStore(Path(directory) / "history.sqlite3")
            sample = [{"seat_id": 1, "won": True,
                       "hero": ["ellie", "ellie"], "equipment": ["锈剑"],
                       "synergy": ["role:剑士:1"]}]
            store.record_chess_round("game", 2, sample)
            store.record_chess_round("game", 2, sample)
            rates = store.chess_rates(2)
            self.assertEqual(rates["hero"]["ellie"], {"plays": 1, "wins": 1})
            self.assertEqual(rates["equipment"]["锈剑"], {"plays": 1, "wins": 1})
            self.assertEqual(rates["synergy"]["role:剑士:1"], {"plays": 1, "wins": 1})

    def test_round_result_records_only_real_players(self):
        from wujiang.platform.http import runtime

        with tempfile.TemporaryDirectory() as directory:
            store = MatchHistoryStore(Path(directory) / "history.sqlite3")
            with patch.object(runtime, "MATCH_HISTORY_STORE", store):
                chess = AutoChessState(4, seed=21, learning_enabled=True)
                chess.start()
                for seat_id in chess.players:
                    chess.players[seat_id].pieces.append(ChessPiece(str(seat_id), "ellie", x=0, y=seat_id))
                chess.phase = "battle"
                chess.matches = [ChessMatch(1, 2, result={"winner": 1, "damage": 1}),
                                 ChessMatch(3, 4, result={"winner": 2, "damage": 1})]
                chess._finish_round()
                rates = store.chess_rates(1)
                self.assertEqual(rates["hero"]["ellie"], {"plays": 4, "wins": 2})
                self.assertEqual(rates["formation"]["ellie:back"], {"plays": 4, "wins": 2})
                self.assertEqual(rates["economy"]["1:1"], {"plays": 4, "wins": 2})
                with closing(sqlite3.connect(store.db_path)) as connection:
                    saved = connection.execute("SELECT COUNT(*) FROM chess_ai_rounds").fetchone()[0]
                self.assertEqual(saved, 4)


if __name__ == "__main__":
    unittest.main()
