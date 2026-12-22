from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from wujiang.tactical.engine.core import Position, QueuedAction, ReactionWindow  # noqa: E402
from wujiang.tactical.heroes.registry import create_battle  # noqa: E402
from wujiang.tactical.rooms.multiplayer import (  # noqa: E402
    RoomError,
    RoomRegistry,
    hero_lookup,
    normalize_simulation_speed,
    pending_preview_select_step,
    pick_roster_by_count,
    pick_roster_by_points,
    random_room_hero_codes,
)
from wujiang.platform.http.server import normalize_public_base_url  # noqa: E402


class MultiplayerRoomTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        environment = mock.patch.dict("os.environ", {
            "WUJIANG_AUTOCHESS_DIR": temporary.name,
            "WUJIANG_REPLAY_RECORDING": "full",
        })
        environment.start()
        self.addCleanup(environment.stop)
        # These room scenarios exercise actions or visibility after a known opener.
        # Initiative itself is exercised by the unpatched opening-rule scenario.
        opening_player = {
            "test_ai_seat_automatically_plays_its_active_turn": 2,
            "test_ai_seat_uses_protection_reaction_instead_of_skipping": 1,
            "test_ai_seat_uses_protection_reaction_when_attacked_by_stealthed_enemy": 1,
            "test_ai_simulation_recovers_when_queued_actor_left_battlefield": 1,
            "test_ai_simulation_recovers_when_staged_payload_becomes_illegal": 2,
            "test_ai_seat_can_fire_instant_skill_during_enemy_turn": 1,
            "test_active_units_only_show_current_turn_bundle_in_classic_multihero_mode": 2,
            "test_player_can_reclaim_running_battle_seat_by_name_after_token_loss": 1,
            "test_enemy_stealthed_units_are_hidden_from_viewer_state": 1,
            "test_clone_label_is_only_visible_to_owner_view": 1,
            "test_enemy_view_cannot_identify_n_split_clones_by_mana_or_skill_text": 1,
            "test_classic_room_can_start_with_human_spectator_seat_and_ai_only_rosters": 1,
            "test_ai_only_room_progresses_incrementally_and_records_replay_steps": 1,
            "test_ai_only_6v6_with_split_actor_prepares_without_enumerating_combinations": 2,
        }.get(self._testMethodName)
        if opening_player is not None:
            initiative = mock.patch(
                "wujiang.tactical.heroes.registry.opening_player_for_units",
                return_value=opening_player,
            )
            initiative.start()
            self.addCleanup(initiative.stop)
        if self._testMethodName in {
            "test_multi_seat_classic_room_enforces_seat_owned_control",
            "test_clone_truth_is_visible_to_allied_team_view_but_hidden_from_enemy_team",
        }:
            # These fixtures require the host to act first with three or four
            # independent seats. The duel-only opener is not consulted here.
            order = mock.patch(
                "wujiang.tactical.heroes.registry.start_order_key",
                side_effect=lambda unit, *, tie_breaker=0: (-unit.owner_seat_id,),
            )
            order.start()
            self.addCleanup(order.stop)
        self.registry = RoomRegistry()

    def advance_ai_step(self, room) -> int:
        if room.pending_simulation_action is not None:
            room.pending_simulation_action["next_due_at"] = 0
        return room._advance_simulation_due(force_steps=1)

    def finish_current_ai_action(self, room, *, limit: int = 24) -> None:
        expected_id = None
        if room.pending_simulation_action is not None:
            expected_id = int(room.pending_simulation_action.get("id") or 0)
        for _ in range(limit):
            progressed = self.advance_ai_step(room)
            if progressed <= 0:
                break
            if expected_id is None:
                if room.pending_simulation_action is not None:
                    expected_id = int(room.pending_simulation_action.get("id") or 0)
                continue
            if room.pending_simulation_action is None and room.last_action_id >= expected_id:
                break

    def test_random_mode_samples_unique_heroes_across_both_sides(self) -> None:
        player1_roster, player2_roster = random_room_hero_codes(3)

        self.assertEqual(len(player1_roster), 3)
        self.assertEqual(len(player2_roster), 3)
        self.assertEqual(len(set(player1_roster + player2_roster)), 6)

    def test_random_and_manual_selection_respect_the_published_hero_pool(self) -> None:
        catalog = hero_lookup()
        for row in range(30, 36):
            self.assertIn(f"excel_r{row:03d}", catalog)
        # R038 has since shipped. Temporarily withhold a real hero from the
        # public catalog to exercise the same boundary as an unfinished kit.
        withheld = "excel_r038"
        self.assertIn(withheld, catalog)
        published = [hero for code, hero in catalog.items() if code != withheld]
        with mock.patch("wujiang.tactical.rooms.multiplayer._room_hero_catalog", return_value=published):
            self.assertNotIn(withheld, hero_lookup())
            with mock.patch("wujiang.tactical.rooms.multiplayer.random.sample",
                            side_effect=lambda pool, count: list(pool)[:count]) as sample:
                rosters = random_room_hero_codes(3, team_count=4)
            self.assertNotIn(withheld, sample.call_args.args[0])
            self.assertEqual(len(rosters), 4)
            self.assertTrue(all(withheld not in roster for roster in rosters))
            room, _, host_token = self.registry.create_room("Alice")
            with self.assertRaises(RoomError):
                room.select_hero(host_token, withheld)

    def test_create_and_join_room_assign_distinct_player_seats(self) -> None:
        room, host_player_id, host_token = self.registry.create_room("Alice")
        guest_player_id, guest_token = room.join("Bob")

        self.assertEqual(host_player_id, 1)
        self.assertEqual(guest_player_id, 2)

        host_view = room.serialize_state(host_token, base_url="http://example.test")
        guest_view = room.serialize_state(guest_token, base_url="http://example.test")

        self.assertEqual(host_view["room"]["viewer_player_id"], 1)
        self.assertEqual(guest_view["room"]["viewer_player_id"], 2)
        self.assertEqual(host_view["room"]["invite_url"], f"http://example.test/?room={room.room_id}")

    def test_open_lobby_same_name_still_claims_open_second_seat(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")

        guest_player_id, guest_token = room.join("Alice")
        host_view = room.serialize_state(host_token)
        guest_view = room.serialize_state(guest_token)

        self.assertEqual(guest_player_id, 2)
        self.assertNotEqual(host_token, guest_token)
        self.assertEqual(host_view["room"]["viewer_player_id"], 1)
        self.assertEqual(guest_view["room"]["viewer_player_id"], 2)

    def test_room_registry_lists_multihero_room_summaries(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.join("Bob")
        room.select_hero(host_token, "ellie", 2)

        rooms = self.registry.list_rooms(base_url="http://example.test")

        self.assertEqual(len(rooms), 1)
        summary = rooms[0]
        self.assertEqual(summary["room_id"], room.room_id)
        self.assertEqual(summary["status"], "lobby")
        self.assertFalse(summary["can_join"])
        self.assertEqual(summary["occupied_seat_count"], 2)
        self.assertEqual(summary["invite_url"], f"http://example.test/?room={room.room_id}")
        self.assertEqual(summary["seats"][0]["name"], "Alice")
        self.assertEqual(summary["seats"][0]["hero_counts"], {"ellie": 2})
        self.assertEqual(summary["seats"][0]["hero_summary"], "艾莉 × 2")
        self.assertEqual(summary["seats"][1]["name"], "Bob")

    def test_classic_room_supports_duplicate_multi_selection(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.join("Bob")

        room.select_hero(host_token, "ellie", 1)
        room.select_hero(host_token, "ellie", 1)
        room.select_hero(host_token, "bard", 1)
        room.select_hero(host_token, "ellie", -1)

        seat = room.serialize_state(host_token)["room"]["seats"][0]
        self.assertEqual(seat["hero_counts"], {"bard": 1, "ellie": 1})
        self.assertEqual(seat["hero_total_count"], 2)
        self.assertEqual(seat["hero_summary"], "吟游诗人 × 1 / 艾莉 × 1")
        self.assertIsNone(seat["hero_code"])

    def test_room_cannot_start_until_both_players_select_at_least_one_hero(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "ellie", 2)

        with self.assertRaises(RoomError):
            room.start_battle(guest_token)

        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)

        self.assertEqual(room.status, "battle")
        self.assertIsNotNone(room.battle)
        self.assertEqual(len(room.battle.hero_units(1)), 2)
        self.assertEqual(len(room.battle.hero_units(2)), 1)
        self.assertEqual(room.battle.width, 10)
        self.assertEqual(room.battle.height, 10)

    def test_host_can_switch_room_mode_in_lobby_and_clear_existing_rosters(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "ellie", 2)
        room.select_hero(guest_token, "bard", 1)

        room.set_mode(host_token, "random")

        room_state = room.serialize_state(host_token)["room"]
        self.assertEqual(room_state["mode"], "random")
        self.assertEqual(room_state["mode_name"], "随机选人")
        self.assertEqual(room_state["seats"][0]["hero_counts"], {})
        self.assertEqual(room_state["seats"][1]["hero_counts"], {})
        self.assertTrue(room_state["configuration_ready"])
        self.assertFalse(room_state["can_start"])
        self.assertIn("确认准备", room_state["start_blocker"])

    def test_host_can_limit_heroes_and_trim_overflow_from_the_end(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.join("Bob")
        room.select_hero(host_token, "ellie")
        room.select_hero(host_token, "ellie")
        room.select_hero(host_token, "bard")
        self.assertEqual(room.seats[1].hero_counts, {"ellie": 2, "bard": 1})

        room.set_hero_limit(host_token, 2)

        self.assertEqual(room.hero_limit, 2)
        # 标签从下往上砍：最后加的 bard 先掉，留下两个 ellie。
        self.assertEqual(room.seats[1].hero_counts, {"ellie": 2})
        self.assertEqual(room.serialize_state(host_token)["room"]["hero_limit"], 2)

        with self.assertRaises(RoomError) as exc:
            room.select_hero(host_token, "bard")
        self.assertIn("最多选择 2", str(exc.exception))

        room.set_hero_limit(host_token, 0)
        room.select_hero(host_token, "bard")
        self.assertEqual(room.seats[1].hero_counts, {"ellie": 2, "bard": 1})

    def test_recommended_roster_cannot_exceed_hero_limit(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_hero_limit(host_token, 1)

        with self.assertRaises(RoomError) as exc:
            room.set_roster(host_token, ["ellie", "bard"])
        self.assertIn("最多选择 1", str(exc.exception))
        self.assertEqual(room.seats[1].hero_counts, {})

    def test_host_can_set_turn_timeout_or_disable_it(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        self.assertEqual(room.turn_timeout_seconds, 0)

        room.set_turn_timeout(host_token, 30)
        self.assertEqual(room.turn_timeout_seconds, 30)
        self.assertEqual(room.serialize_state(host_token)["room"]["turn_timeout_seconds"], 30)

        room.set_turn_timeout(host_token, 0)
        self.assertEqual(room.turn_timeout_seconds, 0)
        self.assertEqual(room.serialize_state(host_token)["room"]["turn_timeout_seconds"], 0)
        self.assertEqual(room.serialize_state(host_token)["room"]["turn_timer"]["duration_seconds"], 0)

        with self.assertRaises(RoomError):
            room.set_turn_timeout(host_token, 90)

    def test_skirmish_room_defaults_to_thirty_full_rounds(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        self.assertEqual(room.round_limit, 30)
        self.assertEqual(room.hero_turn_limit, 0)
        self.assertIsNone(room.turn_limit_winner)
        payload = room.serialize_state(host_token)["room"]
        self.assertEqual(payload["round_limit"], 30)
        self.assertEqual(payload["hero_turn_limit"], 0)
        self.assertIsNone(payload["turn_limit_winner"])

    def test_host_can_set_board_size_used_by_battle(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        self.assertEqual(room.board_width, 10)
        self.assertEqual(room.board_height, 10)
        self.assertEqual(room.serialize_state(host_token)["room"]["board_width"], 10)

        room.set_board_size(host_token, 12, 8)
        self.assertEqual((room.board_width, room.board_height), (12, 8))

        with self.assertRaises(RoomError):
            room.set_board_size(host_token, 5, 10)
        with self.assertRaises(RoomError):
            room.set_board_size(host_token, 10, 101)

        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "ellie")
        room.select_hero(host_token, "bard", seat_id=2)
        room.start_battle(host_token)
        self.assertEqual(room.battle.width, 12)
        self.assertEqual(room.battle.height, 8)

    def test_auto_configure_fills_open_seats_with_ai_and_heroes(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_hero_limit(host_token, 2)
        room.auto_configure(host_token, method="count", count=2)

        seats = room.serialize_state(host_token)["room"]["seats"]
        self.assertTrue(seats[1]["is_ai"])
        self.assertEqual(seats[0]["hero_total_count"], 2)
        self.assertEqual(seats[1]["hero_total_count"], 2)
        self.assertTrue(seats[0]["is_human"])
        self.assertEqual(len(seats[0]["hero_counts"]), 2)

    def test_auto_configure_by_count_can_repeat_heroes(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        tiny = [{"code": "ellie", "level": 3}, {"code": "bard", "level": 2}]
        with mock.patch("wujiang.tactical.rooms.multiplayer.heroes_catalog", return_value=tiny):
            room.auto_configure(host_token, method="count", count=4, allow_duplicates=True)

        seat = room.seats[1]
        self.assertEqual(seat.hero_total_count, 4)
        self.assertGreater(max(seat.hero_counts.values()), 1)

    def test_auto_configure_by_points_stays_within_budget(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.auto_configure(host_token, method="points", points=15, allow_duplicates=False)
        lookup = hero_lookup()
        for seat in room.seats.values():
            total = sum(int(lookup[code]["level"]) * count for code, count in seat.hero_counts.items())
            self.assertGreaterEqual(seat.hero_total_count, 1)
            self.assertLessEqual(total, 15)
            self.assertLessEqual(seat.hero_total_count, 12)
            self.assertEqual(len(seat.hero_counts), seat.hero_total_count)

    def test_auto_configure_by_points_can_repeat_when_budget_allows(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        tiny = [{"code": "ellie", "level": 5}]
        with mock.patch("wujiang.tactical.rooms.multiplayer.heroes_catalog", return_value=tiny):
            room.auto_configure(host_token, method="points", points=15, allow_duplicates=True)

        seat = room.seats[1]
        self.assertEqual(seat.hero_counts.get("ellie"), 3)

    def test_pick_roster_helpers_follow_count_and_point_rules(self) -> None:
        import random as random_module

        choices = [("low", 2), ("mid", 5), ("high", 9)]
        counted = pick_roster_by_count(choices, 3, allow_duplicates=False, rng=random_module.Random(1))
        self.assertEqual(len(counted), 3)
        self.assertEqual(len(set(counted)), 3)
        repeated = pick_roster_by_count(choices, 4, allow_duplicates=True, rng=random_module.Random(2))
        self.assertEqual(len(repeated), 4)
        self.assertGreater(max(repeated.count(code) for code in set(repeated)), 1)
        budgeted = pick_roster_by_points(choices, 12, allow_duplicates=False, rng=random_module.Random(3))
        self.assertLessEqual(sum(dict(choices)[code] for code in budgeted), 12)
        self.assertEqual(len(budgeted), len(set(budgeted)))
        stacked = pick_roster_by_points(choices, 12, allow_duplicates=True, rng=random_module.Random(0))
        self.assertLessEqual(sum(dict(choices)[code] for code in stacked), 12)
        self.assertTrue(stacked)

    def test_auto_configure_rejects_invalid_count_and_points(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        with self.assertRaises(RoomError):
            room.auto_configure(host_token, method="count", count=13)
        with self.assertRaises(RoomError):
            room.auto_configure(host_token, method="points", points=9)

    def test_hero_limit_rejects_values_outside_1_to_20(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")

        with self.assertRaises(RoomError):
            room.set_hero_limit(host_token, 21)
        with self.assertRaises(RoomError):
            room.set_hero_limit(host_token, -1)

    def test_random_mode_does_not_allow_manual_hero_selection(self) -> None:
        room, _, host_token = self.registry.create_room("Alice", mode="random")

        with self.assertRaises(RoomError):
            room.select_hero(host_token, "ellie")

    def test_host_can_set_random_mode_roster_size_in_lobby(self) -> None:
        room, _, host_token = self.registry.create_room("Alice", mode="random")
        room.join("Bob")

        room.set_random_roster_size(host_token, 3)

        room_state = room.serialize_state(host_token)["room"]
        self.assertEqual(room.random_roster_size, 3)
        self.assertEqual(room_state["random_roster_size"], 3)

    def test_random_mode_roster_size_cannot_exceed_unique_hero_pool(self) -> None:
        room, _, host_token = self.registry.create_room("Alice", mode="random")
        room.join("Bob")

        with self.assertRaises(RoomError) as exc:
            room.set_random_roster_size(host_token, 999)

        self.assertIn("不会出现重复武将", str(exc.exception))

    def test_random_mode_start_assigns_n_random_heroes_per_side(self) -> None:
        room, _, host_token = self.registry.create_room("Alice", mode="random")
        room.join("Bob")
        room.set_random_roster_size(host_token, 3)

        roster1 = ["bard", "dark_human", "fire_funeral"]
        roster2 = ["doomlight_dragon", "elite_soldier", "ellie"]
        with mock.patch("wujiang.tactical.rooms.multiplayer.random_room_hero_codes", return_value=(roster1, roster2)):
            room.start_battle(host_token)

        self.assertEqual(room.status, "battle")
        self.assertEqual(room.seats[1].hero_total_count, 3)
        self.assertEqual(room.seats[2].hero_total_count, 3)
        self.assertEqual(room.seats[1].expanded_roster(), sorted(roster1))
        self.assertEqual(room.seats[2].expanded_roster(), sorted(roster2))
        self.assertEqual(len(room.battle.hero_units(1)), 3)
        self.assertEqual(len(room.battle.hero_units(2)), 3)

        expected_battle = create_battle(roster1, roster2)
        self.assertEqual(room.battle.width, room.board_width)
        self.assertEqual(room.battle.height, room.board_height)
        self.assertEqual(
            [room.battle.get_unit(unit_id).hero_code for unit_id in room.battle.turn_order_unit_ids],
            [expected_battle.get_unit(unit_id).hero_code for unit_id in expected_battle.turn_order_unit_ids],
        )

    def test_host_can_expand_room_and_configure_extra_ai_seats(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.join("Bob")

        room.set_seat_count(host_token, 4)
        room.set_seat_controller(host_token, 3, "ai")
        room.set_seat_controller(host_token, 4, "ai")
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_team(host_token, 4, 2)

        room_state = room.serialize_state(host_token)["room"]
        self.assertEqual(room_state["seat_count"], 4)
        self.assertEqual(room_state["occupied_seat_count"], 4)
        self.assertEqual(room_state["ai_seat_count"], 2)
        self.assertEqual(room_state["seats"][2]["controller_type"], "ai")
        self.assertEqual(room_state["seats"][2]["team_id"], 1)
        self.assertEqual(room_state["seats"][3]["controller_type"], "ai")
        self.assertEqual(room_state["seats"][3]["team_id"], 2)

    def test_multi_seat_classic_room_enforces_seat_owned_control(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.set_seat_count(host_token, 4)
        room.set_seat_team(host_token, 2, 2)
        room.set_seat_controller(host_token, 3, "ai")
        room.set_seat_controller(host_token, 4, "ai")
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_team(host_token, 4, 2)
        room.select_hero(host_token, "dark_human")
        room.select_hero(guest_token, "fire_funeral")
        room.select_hero(host_token, "bard", seat_id=3)
        room.select_hero(host_token, "ellie", seat_id=4)

        room.start_battle(host_token)

        host_view = room.serialize_state(host_token)
        self.assertEqual(host_view["room"]["viewer_player_id"], 1)
        self.assertEqual(host_view["room"]["viewer_team_id"], 1)
        self.assertEqual(host_view["battle"]["input_player"], 1)
        self.assertEqual(len(host_view["battle"]["active_units"]), 1)
        self.assertEqual(host_view["battle"]["active_units"][0]["name"], "E。暗人")

        allied_ai_unit = next(
            unit
            for unit in room.battle.player_units(1)
            if getattr(unit, "owner_seat_id", None) == 3 and not unit.is_summon
        )
        with self.assertRaises(RoomError):
            room.perform_action(
                host_token,
                {"type": "skill", "unit_id": allied_ai_unit.unit_id, "skill_code": "heal"},
            )

    def test_multi_seat_random_room_uses_per_seat_quotas(self) -> None:
        room, _, host_token = self.registry.create_room("Alice", mode="random")
        room.join("Bob")
        room.set_seat_count(host_token, 4)
        room.set_seat_team(host_token, 2, 2)
        room.set_seat_controller(host_token, 3, "ai")
        room.set_seat_controller(host_token, 4, "ai")
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_team(host_token, 4, 2)
        room.set_random_roster_size(host_token, 2)
        room.set_random_quota(host_token, 1, 1)
        room.set_random_quota(host_token, 3, 1)
        room.set_random_quota(host_token, 2, 1)
        room.set_random_quota(host_token, 4, 1)

        roster1 = ["bard", "dark_human"]
        roster2 = ["doomlight_dragon", "elite_soldier"]
        with mock.patch("wujiang.tactical.rooms.multiplayer.random_room_hero_codes", return_value=(roster1, roster2)):
            with mock.patch.object(room, "_resolve_ai_until_human_input"):
                room.start_battle(host_token)

        self.assertEqual(room.seats[1].expanded_roster(), ["bard"])
        self.assertEqual(room.seats[3].expanded_roster(), ["dark_human"])
        self.assertEqual(room.seats[2].expanded_roster(), ["doomlight_dragon"])
        self.assertEqual(room.seats[4].expanded_roster(), ["elite_soldier"])
        self.assertEqual(
            sorted(
                (unit.hero_code, getattr(unit, "owner_seat_id", None))
                for unit in room.battle.hero_units(1)
            ),
            [("bard", 1), ("dark_human", 3)],
        )
        self.assertEqual(
            sorted(
                (unit.hero_code, getattr(unit, "owner_seat_id", None))
                for unit in room.battle.hero_units(2)
            ),
            [("doomlight_dragon", 2), ("elite_soldier", 4)],
        )

    def test_ai_seat_automatically_plays_its_active_turn(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "bard")
        room.select_hero(host_token, "elite_soldier", seat_id=2)

        room.start_battle(host_token)

        self.assertIsNotNone(room.pending_simulation_action)
        self.assertEqual(room.pending_simulation_action["actor_name"], "精兵")
        self.assertEqual(room.pending_simulation_action["visible_count"], 0)

        self.finish_current_ai_action(room)

        self.assertIsNotNone(room.last_action_meta)
        self.assertEqual(room.last_action_meta["reason"], "ai_turn")
        self.assertEqual(room.last_action_meta["actor_name"], "精兵")
        self.assertTrue(any(step.reason == "ai_turn" for step in room.replay.steps))

    def test_ai_seat_uses_protection_reaction_instead_of_skipping(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "elite_soldier")
        room.select_hero(host_token, "bard", seat_id=2)

        room.start_battle(host_token)

        soldier = next(unit for unit in room.battle.hero_units(1) if unit.hero_code == "elite_soldier")
        bard = next(unit for unit in room.battle.hero_units(2) if unit.hero_code == "bard")
        room.perform_action(host_token, {"type": "attack", "unit_id": soldier.unit_id, "target_unit_id": bard.unit_id})

        self.assertIsNotNone(room.pending_simulation_action)
        self.assertEqual(room.pending_simulation_action["reason"], "ai_chain")
        self.finish_current_ai_action(room)

        self.assertEqual(bard.current_hp, 1.0)
        self.assertGreaterEqual(bard.total_shields(), 1)

    def test_ai_seat_uses_protection_reaction_when_attacked_by_stealthed_enemy(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "dark_human")
        room.select_hero(host_token, "bard", seat_id=2)

        room.start_battle(host_token)

        dark = next(unit for unit in room.battle.hero_units(1) if unit.hero_code == "dark_human")
        bard = next(unit for unit in room.battle.hero_units(2) if unit.hero_code == "bard")
        dark.position = Position(3, 4)
        bard.position = Position(4, 4)

        room.perform_action(host_token, {"type": "skill", "unit_id": dark.unit_id, "skill_code": "stealth"})
        room.perform_action(host_token, {"type": "attack", "unit_id": dark.unit_id, "target_unit_id": bard.unit_id})

        self.assertIsNotNone(room.pending_simulation_action)
        self.finish_current_ai_action(room)

        self.assertEqual(bard.current_hp, 1.0)
        self.assertGreaterEqual(bard.total_shields(), 1)

    def test_ai_simulation_recovers_when_queued_actor_left_battlefield(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "elite_soldier")
        room.select_hero(host_token, "bard", seat_id=2)
        room.start_battle(host_token)

        soldier = next(unit for unit in room.battle.hero_units(1) if unit.hero_code == "elite_soldier")
        bard = next(unit for unit in room.battle.hero_units(2) if unit.hero_code == "bard")
        room.pending_simulation_action = None
        soldier.banished = True
        soldier.banish_turns_remaining = 1
        room.battle.pending_chain = ReactionWindow(
            reactive_player_id=2,
            queued_action=QueuedAction(
                action_type="attack",
                actor_id=soldier.unit_id,
                display_name="测试攻击",
                speed=1,
                payload={"type": "attack", "unit_id": soldier.unit_id, "target_unit_id": bard.unit_id},
                target_unit_ids=[bard.unit_id],
                source_player_id=1,
                hostile=True,
            ),
            pending_reactor_ids=[bard.unit_id],
            options_by_unit={bard.unit_id: []},
        )

        self.advance_ai_step(room)
        self.assertIsNotNone(room.pending_simulation_action)
        self.assertEqual(room.pending_simulation_action["reason"], "ai_chain")

        self.finish_current_ai_action(room)

        self.assertIsNone(room.pending_simulation_action)
        self.assertIsNone(room.battle.pending_chain)
        self.assertIn("行动者已不在战场", "".join(room.battle.logs))
        self.assertEqual(room.last_action_meta["reason"], "ai_turn_fallback")

        room.serialize_state(host_token)
        self.assertIsNotNone(room.pending_simulation_action)
        self.assertTrue(str(room.pending_simulation_action["reason"]).startswith("ai_"))

    def test_destroyed_choice_owner_still_routes_to_ai_seat(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "bard")
        room.select_hero(host_token, "excel_r242", seat_id=2)
        room.select_hero(host_token, "excel_r238", seat_id=2)
        room.start_battle(host_token)
        owner = next(unit for unit in room.battle.hero_units(2)
                     if unit.hero_code == "excel_r242")
        ally = next(unit for unit in room.battle.hero_units(2) if unit is not owner)
        room.pending_simulation_action = None
        owner.alive = False
        owner.position = None
        room.battle.units.pop(owner.unit_id)
        room.battle.destroyed_units.append(owner)
        room.battle.pending_damage_choice = {
            "prompt_id": "damage-destroyed-owner", "unit_id": owner.unit_id,
            "player_id": 2, "owner_seat_id": 2, "kind": "hell_sacrifice",
            "action_name": "赤候牺牲", "damage": 0, "event_index": 0,
            "stats": [], "options": [ally.unit_id], "decisions": [],
            "choice_context": {}, "action_payload": {"type": "end_turn"},
        }
        self.assertIs(room._current_prompt_seat(), room.seats[2])
        self.assertEqual(room.battle.to_public_dict()["input_player"], 2)
        planned = room._next_ai_planned_action()
        self.assertIsNotNone(planned)
        self.assertEqual(planned[0]["type"], "damage_choice")
        self.assertEqual(planned[0]["unit_id"], owner.unit_id)

    def test_ai_simulation_recovers_when_stale_skill_actor_left_battlefield_without_visible_log(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_count(host_token, 4)
        room.set_seat_controller(host_token, 2, "ai")
        room.set_seat_controller(host_token, 3, "ai")
        room.set_seat_controller(host_token, 4, "ai")
        room.set_seat_team(host_token, 2, 2)
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_team(host_token, 4, 2)
        room.select_hero(host_token, "ellie", seat_id=3)
        room.select_hero(host_token, "bard", seat_id=2)
        room.start_battle(host_token)

        ellie = next(unit for unit in room.battle.hero_units(1) if unit.hero_code == "ellie")
        bard = next(unit for unit in room.battle.hero_units(2) if unit.hero_code == "bard")
        room.pending_simulation_action = None
        ellie.banished = True
        ellie.banish_turns_remaining = 1
        room.battle.pending_chain = ReactionWindow(
            reactive_player_id=2,
            queued_action=QueuedAction(
                action_type="skill",
                actor_id=ellie.unit_id,
                display_name="吸魔",
                speed=1,
                payload={
                    "type": "skill",
                    "unit_id": ellie.unit_id,
                    "skill_code": "drain_mana",
                    "target_unit_id": bard.unit_id,
                },
                target_unit_ids=[bard.unit_id],
                source_player_id=1,
                hostile=True,
                suppress_logs=True,
            ),
            pending_reactor_ids=[bard.unit_id],
            options_by_unit={bard.unit_id: []},
        )

        self.advance_ai_step(room)
        self.assertIsNotNone(room.pending_simulation_action)
        self.assertEqual(room.pending_simulation_action["reason"], "ai_chain")

        self.finish_current_ai_action(room)

        self.assertIsNone(room.pending_simulation_action)
        self.assertIsNone(room.battle.pending_chain)
        self.assertEqual(room.battle.stale_queued_action_count, 1)
        self.assertNotIn("吸魔", "".join(room.battle.logs))
        self.assertEqual(room.last_action_meta["reason"], "ai_turn_fallback")

        room.serialize_state(host_token)
        self.assertIsNotNone(room.pending_simulation_action)
        self.assertTrue(str(room.pending_simulation_action["reason"]).startswith("ai_"))

    def test_ai_simulation_recovers_when_staged_payload_becomes_illegal(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "bard")
        room.select_hero(host_token, "rock_god", seat_id=2)
        room.start_battle(host_token)

        rock = next(unit for unit in room.battle.hero_units(2) if unit.hero_code == "rock_god")
        room.pending_simulation_action = {
            "id": 999,
            "reason": "ai_turn",
            "payload": {
                "type": "skill",
                "unit_id": rock.unit_id,
                "skill_code": "rock_absorb",
                "stat_name": "not_a_stat",
                "cells": [{"x": 0, "y": 0}],
            },
            "actor_id": rock.unit_id,
            "actor_name": rock.name,
            "cells": [{"x": 0, "y": 0}],
            "visible_count": 99,
            "next_due_at": 0,
        }

        progressed = room._advance_simulation_due(force_steps=1)

        self.assertEqual(progressed, 1)
        self.assertIsNone(room.pending_simulation_action)
        self.assertEqual(room.last_action_meta["reason"], "ai_turn_fallback")
        self.assertTrue(any(step.reason == "ai_turn_failed" for step in room.replay.steps))

    def test_ai_seat_can_fire_instant_skill_during_enemy_turn(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "dark_human")
        room.select_hero(host_token, "n", seat_id=2)

        room.start_battle(host_token)

        dark = next(unit for unit in room.battle.hero_units(1) if unit.hero_code == "dark_human")
        caster = next(unit for unit in room.battle.hero_units(2) if unit.hero_code == "n")
        dark.position = Position(3, 4)
        caster.position = Position(5, 4)
        caster.mana_points = 2
        # Leave a living, actionable target after the hit so the instant
        # control effect has enough value for the standard AI threshold.
        dark.base_stats.defense = 1
        dark.max_health = 2
        dark.current_hp = 2

        room.perform_action(host_token, {"type": "move", "unit_id": dark.unit_id, "x": 4, "y": 4})
        self.assertIsNotNone(room.pending_simulation_action)
        self.assertEqual(room.pending_simulation_action["reason"], "ai_instant")
        self.finish_current_ai_action(room)

        self.assertFalse(dark.turn_ready)
        self.assertIn("磁力波", "".join(room.battle.logs))

    def test_random_mode_opening_player_uses_tiebreaker_stats(self) -> None:
        room, _, host_token = self.registry.create_room("Alice", mode="random")
        room.join("Bob")

        with mock.patch(
            "wujiang.tactical.rooms.multiplayer.random_room_hero_codes",
            return_value=(["fire_funeral"], ["elite_soldier"]),
        ):
            room.start_battle(host_token)

        # 等级从低到高排序：4级精兵先于5级火葬。
        self.assertEqual(room.battle.active_player, 2)

    def test_active_units_only_show_current_turn_bundle_in_classic_multihero_mode(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "dark_human")
        room.select_hero(host_token, "fire_funeral")
        room.select_hero(guest_token, "undead_king_lina")
        room.select_hero(guest_token, "jade")
        room.start_battle(host_token)

        host_view = room.serialize_state(host_token)
        guest_view = room.serialize_state(guest_token)

        self.assertEqual(host_view["battle"]["active_turn_unit_name"], "不死王利娜")
        self.assertEqual(host_view["battle"]["input_player"], 2)
        self.assertEqual(host_view["battle"]["active_units"], [])
        self.assertEqual(len(guest_view["battle"]["active_units"]), 1)
        self.assertEqual(guest_view["battle"]["active_units"][0]["name"], "不死王利娜")

    def test_only_current_input_player_can_submit_actions(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "ellie")
        room.select_hero(host_token, "bard")
        room.select_hero(guest_token, "dark_human")
        room.start_battle(host_token)

        opening_input = room.current_input_player_id()
        current_token = host_token if opening_input == 1 else guest_token
        waiting_token = guest_token if current_token == host_token else host_token

        with self.assertRaises(RoomError):
            room.perform_action(waiting_token, {"type": "end_turn"})

        room.perform_action(current_token, {"type": "end_turn"})
        next_input = room.current_input_player_id()
        next_view = room.serialize_state(host_token if next_input == 1 else guest_token)

        self.assertNotEqual(next_input, opening_input)
        self.assertEqual(next_view["battle"]["input_player"], next_input)
        self.assertTrue(next_view["battle"]["active_units"])

    def test_player_can_reclaim_running_battle_seat_by_name_after_token_loss(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "dark_human")
        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)
        room.perform_action(host_token, {"type": "end_turn"})

        with self.assertRaises(RoomError):
            room.join("Charlie")

        rejoined_player_id, rejoined_token = room.join("Bob")
        guest_view = room.serialize_state(rejoined_token)

        self.assertEqual(rejoined_player_id, 2)
        self.assertEqual(rejoined_token, guest_token)
        self.assertEqual(guest_view["room"]["viewer_player_id"], 2)
        self.assertEqual(guest_view["battle"]["input_player"], 2)
        self.assertTrue(guest_view["battle"]["active_units"])

    def test_spectator_view_hides_action_bundles(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.join("Bob")
        room.select_hero(host_token, "ellie")
        room.select_hero(host_token, "bard")
        room.select_hero(room.seats[2].token, "dark_human")
        room.start_battle(host_token)

        spectator_view = room.serialize_state(None)
        host_view = room.serialize_state(host_token)

        self.assertIsNone(spectator_view["room"]["viewer_player_id"])
        self.assertEqual(spectator_view["battle"]["active_units"], [])
        self.assertTrue(host_view["battle"]["active_units"] or host_view["battle"]["input_player"] != 1)

    def test_enemy_stealthed_units_are_hidden_from_viewer_state(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "dark_human")
        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)

        room.perform_action(host_token, {"type": "skill", "unit_id": room.battle.player_units(1)[0].unit_id, "skill_code": "stealth"})

        host_view = room.serialize_state(host_token)
        guest_view = room.serialize_state(guest_token)

        self.assertEqual(len(host_view["battle"]["units"]), 2)
        self.assertEqual(len(guest_view["battle"]["units"]), 1)
        self.assertEqual(guest_view["battle"]["units"][0]["player_id"], 2)

    def test_clone_label_is_only_visible_to_owner_view(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "element_hunter")
        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)
        hunter = room.battle.player_units(1)[0]

        destinations = hunter.get_skill("earth_walker").preview(room.battle, hunter)["cells"][:3]
        self.assertEqual(len(destinations), 3)
        room.perform_action(host_token, {"type": "skill", "unit_id": hunter.unit_id, "skill_code": "earth_walker", "cells": destinations})

        clone = next(unit for unit in room.battle.all_units() if unit.is_clone)
        host_view = room.serialize_state(host_token)
        guest_view = room.serialize_state(guest_token)
        host_units = {unit["id"]: unit["name"] for unit in host_view["battle"]["units"]}
        guest_units = {unit["id"]: unit["name"] for unit in guest_view["battle"]["units"]}
        host_active_units = {unit["unit_id"]: unit["name"] for unit in host_view["battle"]["active_units"]}

        self.assertEqual(host_units[clone.unit_id], "元素猎人（分身）")
        if clone.unit_id in host_active_units:
            self.assertEqual(host_active_units[clone.unit_id], "元素猎人（分身）")
        self.assertEqual(guest_units[clone.unit_id], "元素猎人")

    def test_clone_truth_is_visible_to_allied_team_view_but_hidden_from_enemy_team(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.set_seat_count(host_token, 4)
        room.set_seat_team(host_token, 2, 2)
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_controller(host_token, 4, "ai")
        _, ally_token = room.join("Charlie")
        room.select_hero(host_token, "n")
        room.select_hero(guest_token, "bard")
        room.select_hero(ally_token, "bard", seat_id=3)
        room.select_hero(host_token, "bard", seat_id=4)
        room.start_battle(host_token)
        caster = next(unit for unit in room.battle.hero_units(1) if unit.hero_code == "n")
        caster.position = Position(4, 4)

        with mock.patch("wujiang.tactical.heroes.next_five.random.choice", side_effect=lambda seq: seq[0]):
            room.perform_action(
                host_token,
                {
                    "type": "skill",
                    "unit_id": caster.unit_id,
                    "skill_code": "split",
                    "cells": [{"x": 3, "y": 3}, {"x": 3, "y": 4}, {"x": 4, "y": 3}],
                },
            )

        clones = [unit for unit in room.battle.all_units() if unit.is_clone]
        ally_view = room.serialize_state(ally_token)
        enemy_view = room.serialize_state(guest_token)
        ally_units = {unit["id"]: unit for unit in ally_view["battle"]["units"]}
        enemy_units = {unit["id"]: unit for unit in enemy_view["battle"]["units"]}

        self.assertEqual(ally_units[caster.unit_id]["name"], "N")
        for clone in clones:
            self.assertEqual(ally_units[clone.unit_id]["name"], "N（分身）")
            self.assertEqual(enemy_units[clone.unit_id]["name"], "N")
            self.assertFalse(enemy_units[clone.unit_id]["is_clone"])


    def test_enemy_view_cannot_identify_n_split_clones_by_mana_or_skill_text(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "n")
        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)
        caster = next(unit for unit in room.battle.hero_units(1) if unit.hero_code == "n")
        caster.position = Position(4, 4)

        with mock.patch("wujiang.tactical.heroes.next_five.random.choice", side_effect=lambda seq: seq[0]):
            room.perform_action(
                host_token,
                {
                    "type": "skill",
                    "unit_id": caster.unit_id,
                    "skill_code": "split",
                    "cells": [{"x": 3, "y": 3}, {"x": 3, "y": 4}, {"x": 4, "y": 3}],
                },
            )

        clones = [unit for unit in room.battle.all_units() if unit.is_clone]
        caster.current_mana = 0.5
        caster.mana_points = 3
        guest_view = room.serialize_state(guest_token)
        units_by_id = {unit["id"]: unit for unit in guest_view["battle"]["units"]}
        visible_caster = units_by_id[caster.unit_id]

        for clone in clones:
            visible_clone = units_by_id[clone.unit_id]
            self.assertEqual(visible_clone["name"], visible_caster["name"])
            self.assertFalse(visible_clone["is_clone"])
            self.assertEqual(visible_clone["mana"], visible_caster["mana"])
            self.assertEqual(visible_clone["max_mana"], visible_caster["max_mana"])
            self.assertEqual(visible_clone["mana_points"], visible_caster["mana_points"])
            self.assertEqual(visible_clone["raw_skill_text"], visible_caster["raw_skill_text"])
            self.assertEqual(visible_clone["raw_trait_text"], visible_caster["raw_trait_text"])

    def test_finished_room_host_can_restart_lobby_with_same_rosters(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "ellie", 2)
        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)
        room.status = "finished"

        with self.assertRaises(RoomError):
            room.restart_lobby(guest_token)
        room.restart_lobby(host_token)
        room_state = room.serialize_state(host_token)["room"]

        self.assertEqual(room.status, "lobby")
        self.assertIsNone(room.battle)
        self.assertFalse(room_state["can_start"])
        self.assertFalse(room_state["can_rematch"])
        self.assertEqual(room_state["seats"][0]["hero_counts"], {"ellie": 2})
        self.assertEqual(room_state["seats"][1]["hero_counts"], {"bard": 1})
        self.assertFalse(room_state["seats"][0]["ready"])
        self.assertFalse(room_state["seats"][1]["ready"])

    def test_host_can_delete_room_but_guest_cannot(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")

        with self.assertRaises(RoomError):
            self.registry.delete_room(room.room_id, guest_token)

        self.registry.delete_room(room.room_id, host_token)

        with self.assertRaises(RoomError):
            self.registry.get_room(room.room_id)

    def test_anyone_can_delete_a_room_with_no_humans(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        self.registry.leave_room(room.room_id, host_token)
        self.assertEqual(room.human_seat_count(), 0)
        self.registry.delete_room(room.room_id, "")
        with self.assertRaises(RoomError):
            self.registry.get_room(room.room_id)

    def test_guest_can_leave_lobby_and_free_their_seat(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")

        deleted, leaving_player_id = self.registry.leave_room(room.room_id, guest_token)
        room_state = room.serialize_state(host_token)["room"]

        self.assertFalse(deleted)
        self.assertEqual(leaving_player_id, 2)
        self.assertFalse(room_state["is_full"])
        self.assertFalse(room_state["seats"][1]["occupied"])
        self.assertIsNone(room_state["seats"][1]["name"])

    def test_host_leave_transfers_host_to_remaining_player(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")

        deleted, leaving_player_id = self.registry.leave_room(room.room_id, host_token)
        guest_view = room.serialize_state(guest_token)["room"]

        self.assertFalse(deleted)
        self.assertEqual(leaving_player_id, 1)
        self.assertEqual(guest_view["host_player_id"], 2)
        self.assertTrue(guest_view["viewer_is_host"])

    def test_last_player_leave_keeps_the_room(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")

        deleted, leaving_player_id = self.registry.leave_room(room.room_id, host_token)

        self.assertFalse(deleted)
        self.assertEqual(leaving_player_id, 1)
        self.assertIs(self.registry.get_room(room.room_id), room)
        self.assertEqual(room.human_seat_count(), 0)

    def test_player_leave_during_battle_surrenders_and_exits(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "ellie")
        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)

        deleted, leaving_player_id = self.registry.leave_room(room.room_id, guest_token)

        self.assertFalse(deleted)
        self.assertEqual(leaving_player_id, 2)
        self.assertEqual(room.status, "finished")
        self.assertEqual(room.battle.winner, 1)
        self.assertFalse(room.serialize_state(host_token)["room"]["seats"][1]["occupied"])

    def test_player_can_surrender_and_finish_battle(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        _, guest_token = room.join("Bob")
        room.select_hero(host_token, "ellie")
        room.select_hero(guest_token, "bard")
        room.start_battle(host_token)

        room.surrender(guest_token)

        self.assertEqual(room.status, "finished")
        self.assertIsNotNone(room.battle)
        self.assertEqual(room.battle.winner, 1)
        self.assertIn("投降", room.battle.logs[-1])

    def test_classic_room_can_start_with_human_spectator_seat_and_ai_only_rosters(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_count(host_token, 4)
        room.set_seat_controller(host_token, 2, "ai")
        room.set_seat_controller(host_token, 3, "ai")
        room.set_seat_controller(host_token, 4, "ai")
        room.set_seat_team(host_token, 2, 2)
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_team(host_token, 4, 2)
        room.select_hero(host_token, "bard", seat_id=3)
        room.select_hero(host_token, "elite_soldier", seat_id=2)

        room.start_battle(host_token)

        room_state = room.serialize_state(host_token)["room"]
        self.assertEqual(room.status, "battle")
        self.assertTrue(room_state["simulation"]["enabled"])
        self.assertTrue(room_state["replay"]["available"])
        self.assertEqual(room_state["seats"][0]["hero_total_count"], 0)

    def test_ai_only_room_progresses_incrementally_and_records_replay_steps(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_count(host_token, 4)
        room.set_seat_controller(host_token, 2, "ai")
        room.set_seat_controller(host_token, 3, "ai")
        room.set_seat_controller(host_token, 4, "ai")
        room.set_seat_team(host_token, 2, 2)
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_team(host_token, 4, 2)
        room.select_hero(host_token, "bard", seat_id=3)
        room.select_hero(host_token, "elite_soldier", seat_id=2)
        room.start_battle(host_token)

        initial_steps = room.replay.step_count
        self.assertIsNotNone(room.pending_simulation_action)
        for _ in range(12):
            room.pending_simulation_action["next_due_at"] = 0
            room.serialize_state(host_token)
            if room.replay.step_count > initial_steps:
                break
        advanced_steps = room.replay.step_count

        self.assertGreater(advanced_steps, initial_steps)
        room.control_simulation(host_token, "pause")
        paused_step = room.replay.last_index
        room.control_simulation(host_token, "step")
        self.assertGreaterEqual(room.replay.last_index, paused_step)
        self.assertTrue(room.simulation_paused)

    def test_ai_only_6v6_with_split_actor_prepares_without_enumerating_combinations(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_board_size(host_token, 16, 16)
        room.set_seat_controller(host_token, 2, "ai")
        for hero_code in ["bard", "dark_human", "elite_soldier", "fire_funeral", "ellie", "jade"]:
            room.select_hero(host_token, hero_code, seat_id=1)
        for hero_code in ["doomlight_dragon", "rock_god", "masamune", "undead_king_lina", "element_hunter", "n"]:
            room.select_hero(host_token, hero_code, seat_id=2)

        started_at = time.perf_counter()
        room.start_battle(host_token)
        elapsed = time.perf_counter() - started_at

        self.assertLess(elapsed, 1.0)
        self.assertIsNotNone(room.pending_simulation_action)
        for _ in range(8):
            if room.pending_simulation_action is not None:
                room.pending_simulation_action["next_due_at"] = 0
            room.serialize_state(host_token)
        self.assertGreater(room.replay.step_count, 1)

    def test_replay_endpoint_uses_spectator_view_before_finish_and_allows_omniscient_after_finish(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_count(host_token, 4)
        room.set_seat_controller(host_token, 2, "ai")
        room.set_seat_controller(host_token, 3, "ai")
        room.set_seat_controller(host_token, 4, "ai")
        room.set_seat_team(host_token, 2, 2)
        room.set_seat_team(host_token, 3, 1)
        room.set_seat_team(host_token, 4, 2)
        room.select_hero(host_token, "bard", seat_id=3)
        room.select_hero(host_token, "elite_soldier", seat_id=2)
        room.start_battle(host_token)

        spectator_replay = room.serialize_replay_step(None, step_index=0, omniscient=True)
        self.assertFalse(spectator_replay["replay"]["omniscient"])
        self.assertEqual(spectator_replay["battle"]["active_units"], [])

        room.surrender(host_token)
        finished_replay = room.serialize_replay_step(None, step_index=room.replay.last_index, omniscient=True)
        self.assertTrue(finished_replay["replay"]["omniscient"])

    def test_normalize_public_base_url_accepts_bare_host_and_trailing_slash(self) -> None:
        self.assertEqual(
            normalize_public_base_url("203.0.113.10:8000/"),
            "http://203.0.113.10:8000",
        )

    def test_normalize_public_base_url_rejects_non_root_urls(self) -> None:
        with self.assertRaises(ValueError):
            normalize_public_base_url("https://example.com/wujiang")

    def test_pending_preview_select_step_keeps_paths_one_cell_at_a_time(self) -> None:
        step, delay = pending_preview_select_step(using_path=True, remaining=6)
        self.assertEqual(step, 1)
        self.assertGreater(delay, 0.1)

        step, delay = pending_preview_select_step(using_path=False, remaining=20)
        self.assertEqual(step, 20)

    def test_ai_skill_cell_selection_reveals_all_cells_in_one_tick(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "bard")
        room.select_hero(host_token, "elite_soldier", seat_id=2)
        room.start_battle(host_token)

        cells = [{"x": x, "y": y} for y in range(2) for x in range(10)]
        room.pending_simulation_action = {
            "id": 1001,
            "reason": "ai_turn",
            "payload": {"type": "end_turn"},
            "path": [],
            "cells": cells,
            "visible_count": 0,
            "phase": "announce",
            "next_due_at": 0,
        }

        room._advance_pending_simulation_action(ignore_due=True)
        self.assertEqual(room.pending_simulation_action["visible_count"], 20)
        self.assertEqual(room.pending_simulation_action["phase"], "confirm")

    def test_simulation_speed_accepts_fast_multipliers(self) -> None:
        for value in (0.5, 1, 2, 4, 6, 8, 16):
            self.assertEqual(normalize_simulation_speed(value), float(value))
        with self.assertRaises(RoomError):
            normalize_simulation_speed(3)

    def test_ai_takeover_keeps_human_identity_but_lets_ai_act(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        with self.assertRaises(RoomError):
            room.set_ai_takeover(host_token, True)

        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "ellie")
        room.select_hero(host_token, "bard", seat_id=2)
        room.start_battle(host_token)

        host = room.require_seat(host_token)
        self.assertTrue(host.is_human)
        self.assertFalse(host.is_ai)
        self.assertFalse(host.is_ai_controlled)
        self.assertTrue(room._has_interactive_human_presence())

        room.set_ai_takeover(host_token, True)
        self.assertTrue(host.ai_takeover)
        self.assertTrue(host.is_ai_controlled)
        self.assertTrue(host.is_human)
        self.assertFalse(host.is_ai)
        self.assertFalse(room._has_interactive_human_presence())
        self.assertIn(host.team_id, room.battle.army_ai_players)
        self.assertTrue(
            room.pending_simulation_action is not None
            or str((room.last_action_meta or {}).get("reason") or "").startswith("ai_")
        )

        payload = room.serialize_state(host_token)
        self.assertTrue(payload["room"]["viewer_ai_takeover"])
        self.assertTrue(payload["room"]["seats"][0]["ai_takeover"])
        self.assertTrue(payload["room"]["seats"][0]["is_ai_controlled"])

        with self.assertRaisesRegex(RoomError, "接管"):
            room.perform_action(host_token, {"type": "end_turn"})

        room.set_ai_takeover(host_token, False)
        self.assertFalse(host.ai_takeover)
        self.assertFalse(host.is_ai_controlled)
        self.assertTrue(room._has_interactive_human_presence())
        self.assertNotIn(host.team_id, room.battle.army_ai_players)

        if room._current_prompt_seat() is host and room.battle.winner is None:
            room.perform_action(host_token, {"type": "end_turn"})

    def test_ai_styles_sync_to_battle_for_takeover(self) -> None:
        room, _, host_token = self.registry.create_room("Alice")
        room.set_seat_controller(host_token, 2, "ai")
        room.select_hero(host_token, "ellie")
        room.select_hero(host_token, "bard", seat_id=2)
        room.start_battle(host_token)
        room.set_ai_styles(host_token, hero_ai_style="follow", army_ai_style="hold")
        room.set_ai_takeover(host_token, True)
        host = room.require_seat(host_token)
        self.assertEqual(host.hero_ai_style, "follow")
        self.assertEqual(host.army_ai_style, "hold")
        self.assertEqual(room.battle.hero_ai_styles[host.team_id], "follow")
        self.assertEqual(room.battle.army_ai_styles[host.team_id], "hold")


if __name__ == "__main__":
    unittest.main()
