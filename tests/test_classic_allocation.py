"""Classic lobby sizing and filling are independent of battle and draft logic."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError


class ClassicAllocationTests(unittest.TestCase):
    def setUp(self):
        self.room = GameRoom("TEST42")
        _, self.host = self.room.create_host("Alice")

    def check_allocation(self, quotas, *, size=0, effective=None, limit=0):
        view = self.room.serialize_state(self.host)["room"]
        for state in (view, self.room.serialize_summary()):
            self.assertEqual(state["classic_team_size"], size)
            self.assertEqual(state["classic_effective_team_size"], effective)
            self.assertEqual(state["hero_limit"], limit)
            self.assertEqual([s["classic_quota"] for s in state["seats"]], quotas)
            self.assertEqual([s["classic_limit"] for s in state["seats"]],
                             quotas if size or limit else [0] * len(quotas))

    def test_balanced_suggestions_follow_current_seats_without_randomizing(self):
        room, host = self.room, self.host
        self.check_allocation([1, 1], effective=1)
        room.set_seat_count(host, 3)
        self.check_allocation([1, 1, 2], effective=2)
        room.set_seat_count(host, 4)
        self.check_allocation([1, 1, 1, 1], effective=2)
        room.set_seat_team(host, 2, 2)
        self.check_allocation([3, 1, 1, 1], effective=3)
        room.set_seat_team(host, 3, 3)
        self.check_allocation([2, 1, 2, 1], effective=2)
        room.set_seat_team(host, 4, 4)
        self.check_allocation([1, 1, 1, 1], effective=1)
        self.assertTrue(all(not s.hero_counts for s in room.seats.values()))
        self.assertEqual(room.ai_seat_count(), 0)
        room.set_roster(host, ["ellie", "bard"])
        room.select_hero(host, "bard")
        self.assertEqual(room.seats[1].hero_total_count, 3)

    def test_explicit_sizes_share_remainders_and_recover_after_team_change(self):
        room, host = self.room, self.host
        room.set_hero_limit(host, classic_team_size=2)
        self.check_allocation([2, 2], size=2, effective=2)
        room.set_seat_count(host, 4)
        self.check_allocation([1, 1, 1, 1], size=2, effective=2)
        room.set_seat_team(host, 2, 2)
        self.check_allocation([3, 1, 1, 1], size=2, effective=3)
        room.set_seat_team(host, 2, 1)
        self.check_allocation([1, 1, 1, 1], size=2, effective=2)
        room.set_hero_limit(host, classic_team_size=5)
        self.check_allocation([3, 2, 3, 2], size=5, effective=5)
        room.remove_seat(host, 2)
        self.check_allocation([3, 2, 5], size=5, effective=5)
        room.set_seat_count(host, 2)
        self.check_allocation([5, 5], size=5, effective=5)

    def test_changed_quota_does_not_drop_picks_and_blocks_only_excess_at_start(self):
        room, host = self.room, self.host
        room.set_roster(host, ["ellie", "bard"])
        room.set_hero_limit(host, classic_team_size=2)
        room.set_seat_count(host, 4)
        room.auto_configure(host, method="team")
        self.assertEqual(room.seats[1].hero_counts, {"ellie": 1, "bard": 1})
        with self.assertRaisesRegex(RoomError, "席位 1.*最多选择 1"):
            room.select_hero(host, "ellie")
        with self.assertRaisesRegex(RoomError, "席位 3.*最多选择 1"):
            room.set_roster(host, ["ellie", "bard"], seat_id=3)
        with self.assertRaisesRegex(RoomError, "席位 1.*请移除 1"):
            room.set_ready(host, True)
        with self.assertRaisesRegex(RoomError, "席位 1.*请移除 1"):
            room.start_battle(host)
        room.select_hero(host, "bard", -1)
        room.set_hero_limit(host, classic_team_size=6)
        self.assertIsNone(room._configuration_blocker())
        room.set_ready(host, True)
        self.assertTrue(room.can_start())

    def test_two_vs_two_reaches_battle_with_the_right_owners(self):
        for count, owners in ((2, [[1, 1], [2, 2]]), (4, [[1, 2], [3, 4]])):
            with self.subTest(seats=count):
                room = GameRoom("TEST43", seat_count=count)
                _, token = room.create_host("Alice")
                room.set_hero_limit(token, classic_team_size=2)
                with patch("wujiang.tactical.rooms.multiplayer.auto_configure_hero_choices",
                           return_value=[("ellie", 3), ("bard", 1)]):
                    room.auto_configure(token, method="team")
                room.set_ready(token, True)
                room.start_battle(token, require_confirmation=True)
                self.assertEqual([sorted(u.owner_seat_id for u in room.battle.hero_units(team))
                                  for team in (1, 2)], owners)
                with self.assertRaises(RoomError):
                    room.set_hero_limit(token, classic_team_size=3)

    def test_swap_and_remove_keep_host_picks_and_recompute_limits(self):
        room, host = self.room, self.host
        room.set_hero_limit(host, classic_team_size=3)
        room.set_seat_count(host, 4)
        room.set_roster(host, ["ellie", "bard"])
        room.claim_seat(host, 3)
        self.assertEqual(room.seats[3].hero_counts, {"ellie": 1, "bard": 1})
        self.assertEqual(room.host_player_id, 3)
        self.check_allocation([2, 1, 2, 1], size=3, effective=3)
        room.remove_seat(host, 1)
        self.assertEqual(room.host_player_id, 2)
        self.assertEqual(room.seats[2].hero_counts, {"ellie": 1, "bard": 1})
        self.check_allocation([2, 1, 3], size=3, effective=3)

    def test_top_up_keeps_each_human_and_ai_roster_and_is_idempotent(self):
        room, host = self.room, self.host
        room.set_seat_count(host, 4)
        _, guest = room.join("Bob")
        room.set_seat_controller(host, 3, "ai")
        room.set_hero_limit(host, classic_team_size=5)
        room.select_hero(host, "ellie")
        room.select_hero(guest, "bard")
        room.select_hero(host, "bard", seat_id=3)
        room.auto_configure(host, method="team")
        self.assertEqual(room.ai_seat_count(), 2)
        self.assertEqual(room.seats[2].token, guest)
        self.assertEqual([s.hero_total_count for s in room.seats.values()], [3, 2, 3, 2])
        for player, original in ((1, "ellie"), (2, "bard"), (3, "bard")):
            self.assertEqual(room.seats[player].hero_counts[original], 1)
        room.set_ready(guest, True)
        before = [dict(s.hero_counts) for s in room.seats.values()]
        version = room.version
        room.auto_configure(host, method="team")
        self.assertEqual(room.version, version)
        self.assertTrue(room.seats[2].ready)
        self.assertEqual(before, [s.hero_counts for s in room.seats.values()])

    def test_nominal_count_and_points_cannot_bypass_limits(self):
        room, host = self.room, self.host
        room.set_seat_count(host, 3)
        room.set_hero_limit(host, classic_team_size=3)
        self.check_allocation([2, 1, 3], size=3, effective=3)
        with self.assertRaisesRegex(RoomError, "席位 2.*最多选择 1"):
            room.auto_configure(host, method="count", count=2)
        self.assertEqual(room.ai_seat_count(), 0)
        room.auto_configure(host, method="points", points=50)
        self.assertEqual([s.hero_total_count for s in room.seats.values()], [2, 1, 3])
        room.set_hero_limit(host, 4)
        self.check_allocation([4, 4, 4], limit=4)
        room.set_seat_count(host, 4)
        self.check_allocation([4, 4, 4, 4], limit=4)
        room.auto_configure(host, method="team")
        self.assertTrue(all(s.hero_total_count == 4 for s in room.seats.values()))
        room.set_hero_limit(host, classic_team_size=0)
        self.check_allocation([1, 1, 1, 1], effective=2)
        self.assertTrue(all(s.hero_total_count == 4 for s in room.seats.values()))

    def test_team_fill_rejects_short_catalog_atomically_and_can_allow_duplicates(self):
        room, host = self.room, self.host
        room.set_hero_limit(host, classic_team_size=2)
        room.select_hero(host, "ellie")
        version = room.version
        with patch("wujiang.tactical.rooms.multiplayer.auto_configure_hero_choices", return_value=[("ellie", 2)]):
            with self.assertRaises(RoomError):
                room.auto_configure(host, method="team")
            self.assertEqual(room.version, version)
            self.assertTrue(room.seats[2].can_join)
            self.assertEqual(room.seats[1].hero_counts, {"ellie": 1})
            room.auto_configure(host, method="team", allow_duplicates=True)
        self.assertTrue(all(s.hero_counts == {"ellie": 2} for s in room.seats.values()))

    def test_api_settings_fill_and_reset(self):
        from wujiang.tactical import api

        def post(function, **data):
            ctx = SimpleNamespace(handler=object(), payload=dict(room_id=self.room.room_id, player_token=self.host, **data))
            with patch.object(api.ROOMS, "get_room", return_value=self.room), \
                    patch.object(api, "request_base_url", return_value="http://example.test"), \
                    patch.object(api, "json_response") as response:
                function(ctx)
            _, status, body = response.call_args.args
            self.assertEqual(status, 200)
            return body["room"]

        payload = post(api.post_rooms_set_hero_limit, classic_team_size=2)
        self.assertEqual([s["classic_quota"] for s in payload["seats"]], [2, 2])
        payload = post(api.post_rooms_auto_configure, method="team")
        self.assertEqual([s["hero_total_count"] for s in payload["seats"]], [2, 2])
        self.assertTrue(payload["seats"][1]["is_ai"])
        payload = post(api.post_rooms_set_hero_limit, classic_team_size=0)
        self.assertEqual([s["classic_limit"] for s in payload["seats"]], [0, 0])

    def test_permissions_and_invalid_sizes_do_not_change_room(self):
        room, host = self.room, self.host
        _, guest = room.join("Bob")
        before = room.version
        with self.assertRaises(RoomError):
            room.set_hero_limit(guest, classic_team_size=2)
        with self.assertRaises(RoomError):
            room.auto_configure(guest, method="team")
        for size in (-1, 21, 1.5, "bad", True, []):
            with self.subTest(size=size), self.assertRaises(RoomError):
                room.set_hero_limit(host, classic_team_size=size)
        with self.assertRaises(RoomError):
            room.set_hero_limit(host, 4, classic_team_size=2)
        self.assertEqual(room.version, before)
        room.set_hero_limit(host, classic_team_size="20")
        self.check_allocation([20, 20], size=20, effective=20)

    def test_nonclassic_rooms_and_old_saves_are_unaffected(self):
        room, host = self.room, self.host
        room.set_seat_count(host, 4)
        del room.classic_team_size
        self.room = room = deepcopy(room)
        self.check_allocation([1, 1, 1, 1], effective=2)
        for mode in ("random", "bp"):
            room.set_mode(host, mode)
            version = room.version
            with self.assertRaises(RoomError):
                room.auto_configure(host, method="team")
            with self.assertRaises(RoomError):
                room.set_hero_limit(host, classic_team_size=2)
            self.assertEqual(room.version, version)
            view = room.serialize_state(host)["room"]
            self.assertNotIn("classic_team_size", view)
            self.assertTrue(all("classic_quota" not in s for s in view["seats"]))
        room.set_mode(host, "classic")
        self.check_allocation([1, 1, 1, 1], effective=2)


if __name__ == "__main__":
    unittest.main()
