"""Personal profile aggregates and page details must share the account's match history."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.platform.app_settings import RoomSettings
from wujiang.platform.auth import UserStore
from wujiang.platform.http import runtime
from wujiang.platform.http.context import RequestContext
from wujiang.platform.match_history import MatchHistoryStore
from wujiang.tactical import api
from wujiang.tactical.rooms.history import record_finished_room_history
from wujiang.tactical.rooms.multiplayer import GameRoom


NOW = 1_800_000_000


class MatchProfileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.history = MatchHistoryStore(self.root / "matches.db")
        self.enterContext(patch.object(runtime, "MATCH_HISTORY_STORE", self.history))

    def record(self, number, *, age=0, won=True, heroes=("a",), user=10, mode="classic", **extra):
        match = {
            "match_id": f"M-{number:03d}", "mode": mode, "mode_name": mode.upper(),
            "finished_at": NOW - age * 86400, "duration_seconds": 60 + number,
            "seats": [{"player_id": 3, "team_id": 1, "name": "A",
                       "hero_roster": [{"code": code, "name": code.upper(), "count": 1} for code in heroes]}],
            "winner_team_id": 1 if won else 2, **extra,
        }
        self.history.record_match(
            match=match, participants=[{"user_id": user, "seat_id": 3, "team_id": 1, "result": "win" if won else "loss"}])

    def test_newest_first_streaks_paging_and_filters_use_all_matches(self):
        outcomes = ["win", "win", "loss", "win", "win", "win", "loss"] + ["win", "loss"] * 10
        for index, result in enumerate(outcomes):
            self.record(index, age=index, won=result == "win",
                        mode="random" if index < 4 else "bp", heroes=("a", "b") if index < 5 else ("a",))
        self.record(99, age=40, mode="classic")
        self.record(100, user=11, heroes=("private",))

        profile = self.history.profile(10, page="3", page_size="10")
        totals = profile["summary"]
        self.assertEqual((totals["matches"], totals["wins"], totals["losses"]), (28, 16, 12))
        self.assertEqual(totals["win_rate"], round(16 / 28, 4))
        self.assertEqual((totals["win_streak"], totals["best_win_streak"]), (2, 3))
        self.assertEqual(totals["total_seconds"], sum(range(60, 87)) + 159)
        self.assertEqual(profile["recent_results"], outcomes[:20])
        self.assertEqual(profile["total"], 28)
        self.assertEqual(len(profile["matches"]), 8)
        self.assertEqual(profile["matches"][0]["match_id"], "M-020")
        self.assertEqual(profile["matches"][-1]["match_id"], "M-099")
        self.assertEqual([m["mode"] for m in profile["modes"]], ["random", "bp", "classic"])
        self.assertEqual([h["hero_code"] for h in profile["hero_options"]], ["a", "b"])
        self.assertEqual(profile["heroes"][0]["recent_results"], outcomes[:10])
        self.assertEqual(profile["heroes"][0]["best_win_streak"], 3)

        with patch("wujiang.platform.match_profile.time.time", return_value=NOW):
            recent = self.history.profile(10, days="7")
            self.assertEqual(recent["total"], 8)
            self.assertEqual(self.history.profile(10, days=30)["total"], 27)
            selected = self.history.profile(10, days=30, mode="random", hero="b", result="loss")
        self.assertEqual((selected["total"], selected["summary"]["matches"]), (1, 4))
        self.assertEqual(selected["summary"]["win_rate"], 0.75)
        self.assertEqual(selected["matches"][0]["match_id"], "M-002")
        self.assertEqual(selected["next_goal"], self.history.progression_overview(10)["next_goal"])
        for item in selected["heroes"]:
            original = next(h for h in profile["heroes"] if h["hero_code"] == item["hero_code"])
            self.assertEqual(item["matches"], 4)
            self.assertEqual(original["mastery_points"], item["mastery_points"])
            self.assertEqual(original["mastery_level"], item["mastery_level"])
        self.assertEqual(self.history.profile(10, hero="private")["summary"]["matches"], 0)

    def test_hero_totals_use_the_players_seat_and_match_each_hero_once(self):
        first = {"hero_code": "a", "player_id": 1, "owner_seat_id": 3, "damage_dealt": 0.125, "kills": 1}
        second = {**first, "damage_dealt": 0.75, "kills": 2, "chain_reactions": 1}
        support = {"hero_code": "b", "player_id": 1, "owner_seat_id": "3", "healing_done": 0.25, "damage_taken": 1}
        teammate = {**first, "owner_seat_id": 1, "kills": 100}
        unknown = {**first, "owner_seat_id": None, "kills": 200}
        self.record(1, heroes=("a", "a", "b"), postgame={
            "hero_stats": [first, second, support, teammate, unknown], "mvp": second,
            "team_stats": [{"team_id": 1, "kills": 303}], "soldier_stats": [teammate]})
        self.record(2, age=1, postgame={"hero_stats": [teammate, unknown], "mvp": teammate})
        self.record(3, age=2, postgame={"hero_stats": [unknown], "mvp": unknown})

        profile = self.history.profile(10)
        summary = profile["summary"]
        self.assertEqual((summary["mvp_count"], summary["stats_matches"], summary["kills"]), (1, 1, 3))
        self.assertEqual((summary["damage_dealt"], summary["damage_taken"], summary["healing_done"]), (0.875, 1, 0.25))
        a, b = profile["heroes"]
        self.assertEqual((a["matches"], a["wins"], a["mastery_points"]), (3, 3, 6))
        self.assertEqual((a["stats_matches"], a["kills"], a["chain_reactions"], a["mvp_count"]), (1, 3, 1, 1))
        self.assertEqual((b["stats_matches"], b["damage_taken"], b["healing_done"], b["mvp_count"]), (1, 1, 0.25, 0))
        self.assertEqual([m["is_mvp"] for m in profile["matches"]], [True, False, False])
        self.assertIsNone(profile["matches"][1]["personal_stats"])
        self.assertEqual(len(profile["matches"][0]["my_heroes"]), 2)

    def test_hero_opponents_are_distinct_enemies_and_only_in_scope(self):
        mine = {"player_id": 3, "team_id": 1, "hero_counts": {"me": 1, "other": 1}}
        ally = {"player_id": 1, "team_id": 1, "hero_code": "friend"}
        missing_team = {"player_id": 2, "hero_code": "unknown"}
        opponent = {"player_id": 4, "team_id": "2", "hero_roster": [{"code": "x", "name": "X", "count": 2}]}
        for age in range(1, 6):
            enemies = {"player_id": 5, "team_id": 2, "hero_counts": {
                code: 1 for code, count in {"x": 5, "y": 4, "z": 3, "d": 2}.items() if age <= count}}
            self.record(age, age=age, won=age <= 3, seats=[mine, ally, missing_team, opponent, enemies])
        self.record(0, seats=[{**mine, "hero_counts": {"other": 1}}, opponent])
        self.record(6, age=8, seats=[mine, opponent])
        self.record(7, age=6, mode="random", seats=[mine, opponent])

        self.assertNotIn("opponents", self.history.profile(10)["heroes"][0])
        with patch("wujiang.platform.match_profile.time.time", return_value=NOW):
            profile = self.history.profile(10, mode="classic", days=7, hero="me", result="loss")
        heroes = {hero["hero_code"]: hero for hero in profile["heroes"]}
        self.assertNotIn("opponents", heroes["other"])
        self.assertEqual(heroes["me"]["first_played_at"], NOW - 5 * 86400)
        self.assertEqual(heroes["me"]["last_played_at"], NOW - 86400)
        opponents = heroes["me"]["opponents"]
        self.assertEqual([o["hero_code"] for o in opponents], ["x", "y", "z"])
        self.assertEqual(opponents[0], {
            "hero_code": "x", "hero_name": "X", "matches": 5, "wins": 3, "losses": 2, "win_rate": 0.6,
        })
        self.assertEqual([o["win_rate"] for o in opponents], [0.6, 0.75, 1.0])

    def test_missing_or_legacy_data_and_empty_accounts(self):
        empty = self.history.profile(10)
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["summary"]["win_rate"], 0)
        self.assertEqual(empty["heroes"], [])
        self.record(1, seats=[None, {"player_id": "3", "hero_counts": {"x": 2, "y": 0, "z": None},
                                     "heroes": [{"code": "x", "name": "X"}]}])
        self.record(2, seats=[{"player_id": 3, "hero_code": "z", "hero_name": "Z"}], postgame={
            "hero_stats": [
                {"owner_seat_id": 3, "hero_code": "z", "kills": None, "damage_dealt": float("nan")},
                {"owner_seat_id": 3, "hero_code": "z", "player_id": 2, "kills": 2},
            ],
        })
        self.record(3, seats=[{"player_id": 3, "hero_roster": [None]}])
        with closing(sqlite3.connect(self.history.db_path)) as db:
            db.execute("UPDATE match_history SET postgame_json = 'invalid', seats_json = 'invalid' WHERE match_id='M-003'")
            db.commit()
        profile = self.history.profile(10)
        self.assertEqual(profile["summary"]["matches"], 3)
        self.assertEqual(profile["summary"]["stats_matches"], 0)
        json.dumps(profile, allow_nan=False)
        self.assertEqual(sorted(item["hero_name"] for item in profile["heroes"]), ["X", "Z"])
        self.assertEqual(profile["matches"][0]["seats"], [])
        self.assertEqual(profile["matches"][2]["seats"][0]["hero_roster"], [{"code": "x", "name": "X", "count": 2}])
        self.assertEqual(self.history.profile(10, hero="z")["total"], 1)

    def test_profile_route_only_returns_the_signed_in_users_data(self):
        users = UserStore(self.root / "auth.db")
        self.enterContext(patch.object(runtime, "AUTH_STORE", users))
        user, token = users.register("profile", "test-profile")
        other, _ = users.register("other", "test-profile")
        self.record(1, user=user.user_id, replay_path="secret-file", postgame={"internal": "secret-postgame"},
                    seats=[{"player_id": 3, "account_user_id": 123, "token": "secret-token",
                            "hero_roster": [{"code": "a", "name": "A", "hidden": "secret-hero"}]}])
        self.record(2, user=other.user_id, heroes=("secret-other",))

        def request(auth, **params):
            handler = SimpleNamespace(headers={"Authorization": f"Bearer {auth}"} if auth else {})
            ctx = RequestContext(handler, "GET", "/api/matches/profile",
                                 query={key: [str(value)] for key, value in params.items()})
            with patch.object(api, "json_response") as response, patch.object(runtime, "json_response", response):
                api.get_match_profile(ctx)
            _, status, result = response.call_args.args
            return status, result

        self.assertEqual(request(None)[0], 401)
        self.assertEqual(request("invalid")[0], 401)
        for invalid in (dict(mode="bad"), dict(days="forever"), dict(days=2), dict(result="bad"),
                        dict(page=0), dict(page_size=31)):
            self.assertEqual(request(token, **invalid)[0], 400)
        status, result = request(token, user_id=other.user_id, hero="a")
        self.assertEqual(status, 200)
        self.assertEqual((result["total"], result["matches"][0]["match_id"]), (1, "M-001"))
        self.assertNotIn("secret", json.dumps(result))
        self.assertNotIn("account_user_id", json.dumps(result))

    def test_completed_match_without_recording_keeps_owned_stats(self):
        room = GameRoom("USER42", room_settings=RoomSettings("full", "off", False))
        _, host = room.create_host("A", account_user_id=10)
        _, guest = room.join("B", account_user_id=11)
        room.set_roster(host, ["ellie"])
        room.set_roster(guest, ["bard"])
        room.start_battle(host)
        room.surrender(guest)
        self.assertTrue(record_finished_room_history(room))
        self.assertFalse(record_finished_room_history(room))
        first = self.history.profile(10)
        second = self.history.profile(11)
        self.assertEqual([p["summary"]["wins"] for p in (first, second)], [1, 0])
        self.assertEqual([p["summary"]["mvp_count"] for p in (first, second)], [1, 0])
        self.assertEqual([p["heroes"][0]["stats_matches"] for p in (first, second)], [1, 1])
        self.assertEqual(first["heroes"][0]["hero_code"], "ellie")
        self.assertEqual(second["heroes"][0]["hero_code"], "bard")
        self.assertTrue(first["matches"][0]["postgame"]["key_turns"])
        self.assertEqual(self.history.profile(10, hero="ellie")["heroes"][0]["opponents"][0]["hero_code"], "bard")
