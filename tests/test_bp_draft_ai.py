"""BP recommendations stay inside the existing legal pool and use public draft data."""

import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.platform.http import runtime
from wujiang.platform.match_history import MatchHistoryStore
from wujiang.tactical.rooms.bp_draft_ai import _value
from wujiang.tactical.rooms.multiplayer import GameRoom


class BPDraftAITests(unittest.TestCase):
    def setUp(self):
        self.known = {}
        self.enterContext(patch("wujiang.tactical.rooms.multiplayer.hero_lookup", return_value=self.known))
        self.store = self.enterContext(patch.object(runtime, "MATCH_HISTORY_STORE", autospec=True))
        self.totals = {}
        self.store.bp_pick_counts.side_effect = lambda lineups: (self.totals, dict.fromkeys(lineups, {}))

    def hero(self, code, level=5, wins=None, **stats):
        base = dict(attack=3, defense=3, speed=3, attack_range=2, mana=5)
        self.known[code] = dict(level=level, stats={**base, **stats})
        if wins is not None:
            self.totals[code] = dict(picks=100, wins=wins)

    def room(self, teams=(1, 2), tier=True):
        room = GameRoom("TESTBP", mode="bp", seat_count=len(teams))
        room.status = "bp"
        for seat, faction in enumerate(teams, start=1):
            room.seats[seat].team_id = faction
        room.bp_first_pick_team = 1
        room.bp_format = "tier" if tier else "full"
        if tier:
            room.bp_hero_pool = tuple(self.known)
            room.bp_tier_plan = [dict(level=5, starter=1, bans=1, picks=1)]
        return room

    def choose(self, room):
        kind, seat = room._bp_sequence()[len(room.bp_actions)]
        legal = room._bp_candidates(kind, seat)
        room._choose_bp_ai(kind, seat, room.seats[seat])
        choice = room.bp_actions[-1]["hero_code"]
        self.assertIn(choice, legal)
        return choice

    def test_global_and_matching_samples_are_not_counted_twice(self):
        self.hero("a")
        hero = self.known["a"]
        once, reliable = dict(picks=1, wins=1), dict(picks=100, wins=60)
        self.assertLess(_value(hero, once, {}), _value(hero, reliable, {}))
        self.assertAlmostEqual(_value(hero, once, once), _value(hero, once, {}))
        self.assertGreater(_value(hero, reliable, dict(picks=25, wins=24)), _value(hero, reliable, {}))
        with tempfile.TemporaryDirectory() as folder:
            store = MatchHistoryStore(Path(folder) / "test.db")
            for i, rules in enumerate(("tier", "full", "full")):
                sample = dict(step=0, rules=rules, allies="[]" if i < 2 else '["x"]', enemies="[]",
                              team=1, hero="a", eligible=["a", "b"], user_id=None)
                store.record_match(match=dict(match_id=str(i), winner_team_id=i+1, bp_choices=[sample]),
                                   participants=[])
            pair = ("[]", "[]")
            total, matching = store.bp_pick_counts([pair])
            self.assertEqual(total["a"], dict(picks=3, wins=1))
            self.assertEqual(matching[pair]["a"], dict(picks=2, wins=1))

    def test_first_seat_protects_first_pick_second_seat_denies_it(self):
        for code, wins in zip("abcd", (90, 70, 50, 40)):
            self.hero(code, wins=wins)
        room = self.room()
        self.assertEqual(self.choose(room), "b")
        self.assertEqual(self.choose(room), "a")
        self.assertEqual(self.choose(room), "c")

    def test_early_allies_reserve_distinct_picks_in_four_seat_draft(self):
        for i, code in enumerate("abcdefgh"):
            self.hero(code, wins=95 - 10 * i)
        room = self.room((1, 1, 2, 3))
        self.assertEqual(self.choose(room), "c")
        self.assertEqual(self.choose(room), "d")

    def test_ffa_bans_use_each_opponents_real_lineup(self):
        for code in "abcdefxyz":
            self.hero(code, wins=50)
        room = self.room((1, 2, 3))
        room.bp_tier_plan.insert(0, dict(level=5, starter=1, bans=0, picks=1))
        for slot, code in enumerate("xyz", 1):
            room._commit_bp_choice("pick", slot, code, room.seats[slot])
        pairs = [room._bp_context(slot)[1:] for slot in (1, 2, 3)]
        self.store.bp_pick_counts.side_effect = None
        self.store.bp_pick_counts.return_value = self.totals, {
            pairs[0]: {"a": dict(picks=30, wins=30)},
            pairs[1]: {"b": dict(picks=20, wins=20)},
            pairs[2]: {"c": dict(picks=40, wins=40)},
        }
        self.assertEqual(self.choose(room), "c")

    def test_sandbox_never_denies_a_hero_only_we_can_afford(self):
        for code in "abcd":
            self.hero(code)
        for code in "ef":
            self.hero(code, 7)
        for code in "gh":
            self.hero(code, 3)
        self.hero("expensive", 9, 95)
        self.hero("threat", 1, 65)
        self.hero("other", 1, 45)
        self.hero("last", 1, 40)
        room = self.room(tier=False)
        for (kind, seat), code in zip(room._bp_sequence(), "abcdefgh"):
            self.assertIn(code, room._bp_candidates(kind, seat))
            room._commit_bp_choice(kind, seat, code, room.seats[seat])
        self.assertEqual(room._bp_total_level(1), 14)
        self.assertEqual(room._bp_total_level(2), 6)
        self.assertIn("expensive", room._bp_candidates("ban", 2))
        self.assertEqual(self.choose(room), "threat")

    def test_compulsory_ban_spares_own_best_when_enemy_only_has_one_legal_pick(self):
        for code in "abcd":
            self.hero(code)
        for code in "ef":
            self.hero(code, 7)
        for code in "gh":
            self.hero(code, 3)
        self.hero("mandatory", 1, 80)
        self.hero("ours", 8, 90)
        self.hero("backup", 8, 40)
        room = self.room(tier=False)
        for (kind, seat), code in zip(room._bp_sequence(), "abcdefgh"):
            room._commit_bp_choice(kind, seat, code, room.seats[seat])
        self.assertEqual(room._bp_candidates("pick", 1), ["mandatory"])
        self.assertCountEqual(room._bp_candidates("ban", 2), ["ours", "backup"])
        self.assertEqual(self.choose(room), "backup")

    def test_sandbox_buys_a_complete_team_instead_of_the_best_single_hero(self):
        self.hero("star", 10, 95)
        for code, wins in zip("abc", (85, 80, 75)):
            self.hero(code, 5, wins)
        for code in "defghijk":
            self.hero(code, 1, 15)
        room = self.room(tier=False)
        for (kind, seat), code in zip(room._bp_sequence(), "defg"):
            room._commit_bp_choice(kind, seat, code, room.seats[seat])
        self.assertIn("star", room._bp_candidates("pick", 1))
        self.assertEqual(self.choose(room), "a")
        self.assertEqual(self.choose(room), "b")

    def test_cold_start_explores_only_close_candidates_without_battle_rng(self):
        self.hero("strong", attack=5)
        self.hero("close", attack=4)
        self.hero("weak", attack=1, defense=1)
        room = self.room()
        room.bp_tier_plan[0]["bans"] = 0
        before = random.getstate()
        with patch("wujiang.tactical.rooms.bp_draft_ai.secrets.choice", side_effect=lambda pool: pool[-1]) as draw:
            self.assertEqual(self.choose(room), "close")
            self.assertEqual(set(draw.call_args.args[0]), {"strong", "close"})
        self.assertEqual(before, random.getstate())
