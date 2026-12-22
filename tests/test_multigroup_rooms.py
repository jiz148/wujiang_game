"""Exercise room actions and per-viewer ownership through the real turn ring."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import StatusEffect
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError, hero_lookup


class MultigroupRoomTests(unittest.TestCase):
    def room(self, teams, *, mode="classic"):
        room = GameRoom("TEAMS", mode=mode)
        room.replay_forced = "full"
        _, host = room.create_host("A")
        room.set_seat_count(host, len(teams))
        tokens = {1: host}
        for seat_id, team in enumerate(teams, start=1):
            if seat_id != 1:
                tokens[seat_id] = room.join(chr(64 + seat_id))[1]
            room.set_seat_team(host, seat_id, team)
        return room, tokens

    def start(self, room, tokens, rosters):
        for seat_id, roster in enumerate(rosters, start=1):
            room.set_roster(tokens[seat_id], roster)
        for token in tokens.values():
            room.set_ready(token, True)
        room.start_battle(tokens[1], require_confirmation=True)

    def test_four_players_skip_used_up_seats_then_begin_again(self):
        room, tokens = self.room([4, 3, 2, 1])
        self.start(room, tokens, [["bard"] * 3, ["elite_soldier"], ["dark_human"] * 2, ["ellie"]])
        self.assertEqual(room.battle.living_teams(), (1, 2, 3, 4))
        for seat_id in (1, 2, 3, 4, 1, 3, 1, 1):
            view = room.serialize_state(tokens[seat_id], advance_due=False)
            self.assertEqual(view["room"]["active_seat_id"], seat_id)
            self.assertEqual(view["battle"]["input_player"], 5 - seat_id)
            self.assertEqual(view["battle"]["active_units"][0]["unit_id"],
                             room.battle.current_turn_unit().unit_id)
            room.perform_action(tokens[seat_id], {"type": "end_turn"})

    def test_two_allies_can_act_consecutively_without_control_of_each_other(self):
        room, tokens = self.room([1, 2, 1, 2])
        self.start(room, tokens, [["bard"] * 2, ["dark_human"], ["elite_soldier"], ["ellie"]])
        for seat_id in (1, 3, 2, 4, 1):
            self.assertEqual(room._current_prompt_seat().player_id, seat_id)
            ally = seat_id + 2 if seat_id < 3 else seat_id - 2
            with self.assertRaises(RoomError):
                room.perform_action(tokens[ally], {"type": "end_turn"})
            own_unit = next(unit for unit in room.battle.all_units() if unit.owner_seat_id == ally)
            with self.assertRaises(RoomError):
                room.perform_action(tokens[ally], {"type": "end_turn", "unit_id": own_unit.unit_id})
            room.perform_action(tokens[seat_id], {"type": "end_turn"})

    def test_ai_preview_obeys_each_factions_stealth_visibility(self):
        room, tokens = self.room([3, 4, 3, 1])
        self.start(room, tokens, [["bard"], ["elite_soldier"], ["dark_human"], ["ellie"]])
        hidden = room.battle.hero_units(3)[0]
        hidden.add_status(StatusEffect("隐身"))
        room.pending_simulation_action = {"actor_id": hidden.unit_id, "target_unit_ids": []}
        for seat_id in (1, 3):
            self.assertIsNotNone(room._visible_pending_action_for_viewer(room.seats[seat_id]))
        with patch.object(room.battle, "stealth_revealed_to", side_effect=lambda unit, team: team == 4):
            self.assertIsNotNone(room._visible_pending_action_for_viewer(room.seats[2]))
            self.assertIsNone(room._visible_pending_action_for_viewer(room.seats[4]))
            self.assertIsNone(room._visible_pending_action_for_viewer(None))
            room.last_action_meta = dict(room.pending_simulation_action)
            self.assertIsNone(room._visible_last_action_for_viewer(room.seats[4]))
            self.assertIsNotNone(room._visible_last_action_for_viewer(room.seats[2]))
            room.pending_simulation_action = {"target_unit_ids": [hidden.unit_id]}
            self.assertEqual(room._visible_pending_action_for_viewer(room.seats[4])["target_unit_ids"], [])
            self.assertEqual(room._visible_pending_action_for_viewer(room.seats[2])["target_unit_ids"], [hidden.unit_id])

    def test_nonconsecutive_sides_and_lobby_validation(self):
        room, tokens = self.room([4, 4, 4])
        with self.assertRaisesRegex(RoomError, "至少两"):
            room.set_ready(tokens[1], True)
        for invalid in (0, 5):
            with self.assertRaises(RoomError):
                room.set_seat_team(tokens[1], 2, invalid)
        with self.assertRaises(RoomError):
            room.set_seat_count(tokens[1], 5)
        with self.assertRaises(RoomError):
            room.set_seat_team(tokens[2], 2, 3)
        room.set_seat_team(tokens[1], 2, 3)
        room.set_roster(tokens[1], ["bard"])
        with self.assertRaisesRegex(RoomError, "绿队"):
            room.set_ready(tokens[1], True)
        room.set_roster(tokens[2], ["ellie"])
        room.set_ready(tokens[1], True)
        room.set_seat_team(tokens[1], 3, 3)
        self.assertFalse(room.seats[1].ready)
        view = room.serialize_state(tokens[1])["room"]
        self.assertEqual(view["seat_count_max"], 4)
        self.assertEqual(view["team_ids"], [3, 4])
        self.assertEqual(set(view["army_orders"]), {3, 4})
        room.start_battle(tokens[1])
        self.assertEqual(room.battle.team_ids, (3, 4))
        room.surrender(tokens[1])
        self.assertEqual(room.battle.winner, 3)
        self.assertEqual(room.serialize_state(tokens[2])["room"]["postgame"]["winner_team_name"], "绿队")

    def test_default_seats_and_quotas_follow_both_paths_into_a_room(self):
        for mode in ("classic", "random"):
            for count, teams, quotas in ((2, [1, 2], [1, 1]), (3, [1, 1, 2], [1, 1, 2]),
                                         (4, [1, 1, 2, 2], [1, 1, 1, 1])):
                with self.subTest(mode=mode, count=count):
                    room = GameRoom("TEAMS", mode=mode, seat_count=count)
                    _, host = room.create_host("A")
                    _, guest = room.join("B")
                    for target in (count, 2, 3, 4, 2):
                        plan = room.serialize_state(host)["room"]["seat_layouts"][target]
                        room.set_seat_count(host, target)
                        view = room.serialize_state(guest)["room"]
                        actual = [s["team_id"] for s in view["seats"]]
                        shares = [s[mode + "_quota"] for s in view["seats"]]
                        self.assertEqual(actual, plan["teams"])
                        self.assertEqual(view["viewer_team_id"], actual[1])
                        if target == count:
                            self.assertEqual((actual, shares), (teams, quotas))
                        if mode == "random":
                            self.assertEqual(view["random_roster_size"], plan["random_size"])
                        self.assertTrue(all(not s["hero_total_count"] for s in view["seats"]))

    def test_random_resize_preserves_explicit_size_and_rejects_partial_changes(self):
        room = GameRoom("TEAMS", mode="random")
        _, host = room.create_host("A")
        version = room.version
        with self.assertRaises(RoomError):
            room.set_seat_count(host, 4, random_roster_size=999)
        self.assertEqual((len(room.seats), room.version), (2, version))
        room.set_seat_count(host, 4, random_roster_size=2)
        self.assertEqual(room.version, version + 1)
        self.assertEqual([s.random_quota for s in room.seats.values()], [1, 1, 1, 1])
        room.remove_seat(host, 2)
        self.assertEqual([s.random_quota for s in room.seats.values()], [1, 1, 2])
        room.remove_seat(host, 3)
        self.assertEqual([s.random_quota for s in room.seats.values()], [2, 2])
        room.set_seat_count(host, 4)
        room.set_random_roster_size(host, 3)
        self.assertEqual([s.random_quota for s in room.seats.values()], [2, 1, 2, 1])
        room.set_random_quota(host, 1, 1)
        room.set_random_quota(host, 2, 2)
        room.join("B")
        room.set_seat_team(host, 4, 3)
        self.assertEqual([s.random_quota for s in room.seats.values()], [1, 2, 3, 3])
        room.set_seat_team(host, 4, 2)
        room.auto_configure(host)
        self.assertEqual([s.random_quota for s in room.seats.values()], [1, 2, 2, 1])

    def test_random_default_recovers_after_an_intermediate_three_against_one(self):
        room = GameRoom("TEAMS", mode="random", seat_count=4)
        _, host = room.create_host("A")
        room.set_seat_team(host, 2, 2)
        self.assertEqual([s.random_quota for s in room.seats.values()], [3, 1, 1, 1])
        room.set_seat_team(host, 3, 1)
        self.assertEqual([s.random_quota for s in room.seats.values()], [1, 1, 1, 1])
        room.set_seat_team(host, 3, 3)
        room.set_seat_count(host, 3)
        self.assertEqual([s.team_id for s in room.seats.values()], [1, 2, 3])
        self.assertEqual([s.random_quota for s in room.seats.values()], [1, 1, 1])

    def test_random_allocates_each_teams_quota_without_duplicates(self):
        room, tokens = self.room([4, 3, 1, 4], mode="random")
        room.set_random_roster_size(tokens[1], 2)
        self.assertEqual([room.seats[i].random_quota for i in tokens], [1, 2, 2, 1])
        room.set_random_quota(tokens[1], 1, 2)
        with self.assertRaisesRegex(RoomError, "紫队"):
            room.start_battle(tokens[1])
        room.set_random_quota(tokens[1], 1, 1)
        codes = ["bard", "elite_soldier", "dark_human", "ellie", "fire_funeral", "jade"]
        with patch("wujiang.tactical.rooms.multiplayer.random.sample", return_value=codes):
            room.start_battle(tokens[1])
        self.assertEqual([room.seats[i].hero_total_count for i in tokens], [1, 2, 2, 1])
        self.assertCountEqual(
            [(u.owner_seat_id, u.hero_code) for u in room.battle.all_units() if not u.is_summon],
            list(zip((3, 3, 2, 2, 1, 4), codes)),
        )

    def test_random_rechecks_pool_after_splitting_a_team(self):
        room, tokens = self.room([1, 2, 1, 2], mode="random")
        limited = dict(list(hero_lookup().items())[:5])
        with patch("wujiang.tactical.rooms.multiplayer.hero_lookup", return_value=limited):
            room.set_random_roster_size(tokens[1], 2)
            room.set_seat_team(tokens[1], 3, 3)
            self.assertEqual(room.seats[3].random_quota, 2)
            with self.assertRaisesRegex(RoomError, "不重复"):
                room.start_battle(tokens[1])
            room.set_random_roster_size(tokens[1], 1)
            self.assertIsNone(room._configuration_blocker())

    def test_three_sides_withdrawal_and_leave_finish_only_at_one_survivor(self):
        room, tokens = self.room([3, 4, 3, 1])
        room.set_turn_timeout(tokens[1], 30)
        self.start(room, tokens, [["bard"], ["elite_soldier"], ["dark_human"], ["ellie"]])
        first_step_count = room.replay.step_count
        room.surrender(tokens[1])
        self.assertEqual(room.status, "battle")
        self.assertEqual(room.battle.living_teams(), (1, 4))
        self.assertFalse(room.serialize_state(tokens[3])["room"]["can_surrender"])
        self.assertGreater(room.replay.step_count, first_step_count)
        self.assertEqual(room._turn_timer_public_state()["prompt_seat_id"], 2)
        with self.assertRaises(RoomError):
            room.surrender(tokens[3])
        room.leave(tokens[3])
        self.assertEqual(room.status, "battle")
        room.leave(tokens[4])
        self.assertEqual(room.status, "finished")
        self.assertEqual(room.battle.winner, 4)
        self.assertEqual(room.battle.win_reason_code, "surrender")
        self.assertEqual(room.battle.summary_events[-1]["action_name"], "投降")
        self.assertIsNone(room.turn_deadline_at)
        self.assertEqual(room.serialize_replay_step(tokens[2], step_index=room.replay.last_index,
                                                    omniscient=True)["battle"]["winner"], 4)

    def test_switching_between_bp_and_custom_keeps_all_players_and_teams(self):
        room, tokens = self.room([1, 2, 3, 4])
        for mode in ("bp", "random", "classic"):
            room.set_mode(tokens[1], mode)
            self.assertEqual(room._team_ids(), (1, 2, 3, 4))
            self.assertEqual([seat.token for seat in room.seats.values()], list(tokens.values()))
            if mode == "bp":
                self.assertEqual(room.bp_wins, {1: 0, 2: 0, 3: 0, 4: 0})
            elif mode == "random":
                self.assertEqual([seat.random_quota for seat in room.seats.values()], [1] * 4)

    def test_bp_preserves_each_players_roster_and_resets_takeover_on_rematch(self):
        room, tokens = self.room([4, 2, 4, 3], mode="bp")
        room.set_bp_settings(tokens[1], team_size=3, level_cap=30, show_win_count=True, bp_format="full")
        for token in tokens.values():
            room.set_ready(token, True)
        room.start_battle(tokens[1], require_confirmation=True)
        picks = {
            1: ["bard", "ellie", "dark_human"],
            2: ["elite_soldier", "masamune", "fire_funeral"],
            3: ["n", "element_hunter", "doomlight_dragon"],
            4: ["jade", "rock_god", "undead_king_lina"],
        }
        reserved = {code for roster in picks.values() for code in roster}
        bans = iter(code for code in hero_lookup() if code not in reserved)
        for kind, slot in room._bp_sequence():
            code = next(bans) if kind == "ban" else picks[slot][len(room._bp_picks(slot))]
            room.bp_choose(tokens[slot], code)
        room.open_bp_assign(tokens[1])
        self.assertTrue(all(room.bp_team_ai.values()))
        with self.assertRaises(RoomError):
            room.set_bp_team_ai(tokens[1], 3, False)
        room.set_bp_team_ai(tokens[3], 3, False)
        room = GameRoom.from_checkpoint_bytes(room.checkpoint_bytes())
        self.assertFalse(room._bp_public_state()["team_ai"][3])
        with patch("wujiang.tactical.heroes.registry.start_order_key",
                   side_effect=lambda unit, **_: (-unit.owner_seat_id,)):
            room.start_battle(tokens[1], require_confirmation=True)
        self.assertEqual(room.status, "battle")
        self.assertEqual(len(room.seats), 4)
        self.assertTrue(room.seats[1].ai_takeover)
        self.assertFalse(room.seats[3].ai_takeover)
        self.assertIsNotNone(room.pending_simulation_action)
        for slot, roster in picks.items():
            self.assertCountEqual(room.seats[slot].expanded_roster(), roster)
        room.surrender(tokens[2])
        room.surrender(tokens[4])
        self.assertEqual(room.battle.winner, 4)
        self.assertEqual(room.bp_wins[4], 1)
        room.restart_lobby(tokens[1])
        self.assertEqual(room.status, "bp")
        self.assertFalse(room.seats[1].ai_takeover)
        self.assertTrue(room.bp_team_ai[3])
        self.assertEqual(room.bp_wins[4], 1)
        self.assertEqual(room.bp_actions, [])
