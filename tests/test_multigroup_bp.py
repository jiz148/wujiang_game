"""Multiplayer drafts must preserve personal ownership through to combat."""
import json
import sys
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError, bp_tier_round_shape, hero_lookup


class MultigroupDraftTests(unittest.TestCase):
    def post_choice(self, room, token, code, step, *, status=400):
        from wujiang.platform.http import runtime
        from wujiang.platform.http.context import RequestContext
        from wujiang.tactical import api

        payload = {"room_id": room.room_id, "player_token": token, "hero_code": code, **step}
        ctx = RequestContext(SimpleNamespace(headers={}), "POST", "/api/rooms/bp/choose", payload=payload)
        with (patch.object(api.ROOMS, "get_room", return_value=room),
              patch.object(runtime.MATCH_HISTORY_STORE, "bp_rates", return_value={}),
              patch.object(api, "request_base_url", return_value=None),
              patch.object(api, "json_response") as reply):
            api.post_rooms_bp_choose(ctx)
        reply.assert_called_once()
        _, actual, result = reply.call_args.args
        self.assertEqual(actual, status, result.get("error"))
        return result

    @staticmethod
    def choice_step(bp):
        return dict(draft_id=bp["draft_id"], step_index=bp["step_index"],
                    kind=bp["current_kind"], participant_id=bp["current_team_id"])

    def draft(self, teams, *, levels=(1, 10), mode="tier", size=3, rounds=2, level_cap=None):
        room = GameRoom("MULTIBP", mode="bp", seat_count=len(teams))
        tokens = {1: room.create_host("A")[1]}
        for seat, team in enumerate(teams, start=1):
            if seat > 1:
                tokens[seat] = room.join(chr(64 + seat))[1]
            room.set_seat_team(tokens[1], seat, team)
        room.set_bp_settings(tokens[1], team_size=size, level_cap=5 * size if level_cap is None else level_cap,
                             show_win_count=True, bp_format=mode,
                             tier_pool=list(levels), tier_rounds=rounds,
                             allow_same_hero=True, rule_mode="fixed", fixed_rule="arena")
        for token in tokens.values():
            room.set_ready(token, True)
        room.start_battle(tokens[1], require_confirmation=True)
        return room, tokens

    def assert_public_order(self, room, state):
        steps = state["draft_steps"]
        order = [(s["kind"], s["participant_id"]) for s in steps]
        self.assertEqual(len(order), state["step_count"])
        self.assertEqual(order, room._bp_sequence())
        self.assertEqual(order[:state["step_index"]], [(a["kind"], a["team_id"]) for a in state["actions"]])
        if state["phase"] == "draft":
            self.assertEqual(order[state["step_index"]], (state["current_kind"], state["current_team_id"]))
        else:
            self.assertEqual(len(order), state["step_index"])

    def test_public_order_tracks_nonempty_rounds_even_when_the_level_repeats(self):
        room, tokens = self.draft([1, 2], levels=(5,), rounds=2)
        room.bp_tier_plan.insert(1, {"level": 10, "steps": []})
        for _ in range(20):
            state = room._bp_public_state()
            self.assert_public_order(room, state)
            self.assertEqual(state["round_levels"], [5, 5])
            self.assertEqual([s["round_index"] for s in state["draft_steps"]],
                             [room._bp_tier_round_at(i)[1] for i in range(state["step_count"])])
            if state["phase"] == "review":
                break
            slot = state["current_team_id"]
            hero = room._bp_candidates(state["current_kind"], slot)[0]
            room.bp_choose(tokens[slot], hero)
        self.assertEqual(state["phase"], "review")
        room.open_bp_assign(tokens[1])
        self.assertEqual(room._bp_public_state()["draft_steps"], [])

    def test_late_ban_cannot_become_a_second_ban_or_a_pick(self):
        room, tokens = self.draft([1, 1, 2, 2], mode="full", size=5)
        first = self.choice_step(room._bp_public_state())
        slot = first["participant_id"]
        token = tokens[slot]
        target, other = room._bp_candidates("ban", slot)[:2]
        # One tab advances, the other is still displaying the first ban.
        result = self.post_choice(room, token, other, first, status=200)
        self.assertEqual(result["room"]["bp"]["step_index"], 1)
        for index, kind in [(1, "ban"), (8, "pick")]:
            while len(room.bp_actions) < index:
                _, current = room._bp_sequence()[len(room.bp_actions)]
                code = next(c for c in room._bp_candidates("ban", current) if c != target)
                room.bp_choose(tokens[current], code)
            self.assertEqual(room._bp_sequence()[index], (kind, slot))
            self.assertIn(target, room._bp_candidates(kind, slot))
            result = self.post_choice(room, token, target, first)
            self.assertIn("步骤已变化", result["error"])
            latest = result["state"]["room"]["bp"]
            self.assertEqual((latest["step_index"], latest["current_kind"]), (index, kind))
            self.assertEqual(len(room.bp_actions), index)
            self.assertFalse(room.bp_choice_samples)
        self.post_choice(room, token, target, self.choice_step(latest), status=200)
        self.assertEqual(room._bp_picks(slot), [target])

    def test_http_requires_the_exact_step_and_authorized_seat(self):
        room, tokens = self.draft([2, 1], levels=(5,), rounds=1)
        bp = room._bp_public_state()
        step = self.choice_step(bp)
        slot = step["participant_id"]
        captain = bp["captains"][slot]
        self.assertNotEqual(captain, slot)
        target = room._bp_candidates(step["kind"], slot)[0]
        for stale in ({}, {**step, "kind": "pick"}, {**step, "participant_id": 3 - slot},
                      {**step, "step_index": False}, {**step, "step_index": "0"}):
            self.post_choice(room, tokens[captain], target, stale)
        self.post_choice(room, tokens[slot], target, step)
        self.assertFalse(room.bp_actions)
        self.post_choice(room, tokens[captain], target, step, status=200)

    def test_reconnect_preserves_draft_but_same_room_rematch_rejects_old_page(self):
        with patch("secrets.choice", side_effect=lambda choices: choices[0]):
            room, tokens = self.draft([1, 2], mode="full")
            first = self.choice_step(room._bp_public_state())
            room = GameRoom.from_checkpoint_bytes(room.checkpoint_bytes())
            self.assertEqual(self.choice_step(room._bp_public_state()), first)
            room._begin_bp()
        new = self.choice_step(room._bp_public_state())
        self.assertNotEqual(first["draft_id"], new["draft_id"])
        self.assertEqual({**first, "draft_id": new["draft_id"]}, new)
        target = room._bp_candidates("ban", 1)[0]
        result = self.post_choice(room, tokens[1], target, first)
        self.assertIn("新的禁选", result["error"])
        self.assertEqual(result["state"]["room"]["bp"]["draft_id"], new["draft_id"])
        self.assertFalse(room.bp_actions)
        del room.bp_draft_id
        restored = GameRoom.from_checkpoint_bytes(room.checkpoint_bytes())
        resumed = self.choice_step(restored._bp_public_state())
        self.assertTrue(resumed["draft_id"])
        self.post_choice(restored, tokens[1], target, resumed, status=200)

    def test_level_one_and_ten_have_enough_unique_picks_even_with_legacy_repeat_flag(self):
        known = hero_lookup()
        for count in (2, 3, 4):
            for level in (1, 10):
                with self.subTest(count=count, level=level):
                    room, tokens = self.draft(range(1, count + 1), levels=(level,), rounds=1)
                    state = room._bp_public_state()
                    self.assertEqual(state["team_ai"], dict.fromkeys(tokens, True))
                    self.assertFalse(room.bp_actions)
                    self.assertFalse(state["allow_same_hero"])
                    self.assertEqual(state["pool_size"], round(len(known) * count / 6))
                    for tail in (1, 10):
                        self.assertGreaterEqual(state["hero_pool_levels"][tail], count)
                    self.assertEqual(state["round_bans"],
                                     min(2, state["hero_pool_levels"][level] // count - 1))
                    pool = [c for c in room.bp_hero_pool if int(known[c]["level"]) == level]
                    for kind, slot in room._bp_sequence():
                        if kind == "pick" and room.bp_actions:
                            with self.assertRaises(RoomError):
                                room.bp_choose(tokens[slot], room.bp_actions[-1]["hero_code"])
                        room.bp_choose(tokens[slot], pool.pop())
                    self.assertEqual(room._bp_phase(), "review")
                    self.assertEqual(len({room._bp_picks(slot)[0] for slot in tokens}), count)

    def test_disallow_short_round_and_overbanning(self):
        for count in (2, 3, 4):
            self.assertIsNone(bp_tier_round_shape(count - 1, player_count=count))
            for available in range(count, 4 * count + 1):
                bans, picks = bp_tier_round_shape(available, player_count=count)
                self.assertEqual(picks, 1)
                self.assertLessEqual((bans + picks) * count, available)
        known = hero_lookup()
        limited = {c: known[c] for c in [code for code, item in known.items() if int(item["level"]) == 10][:3]}
        with patch("wujiang.tactical.rooms.multiplayer.hero_lookup", return_value=limited):
            with self.assertRaisesRegex(RoomError, "足够"):
                self.draft([1, 2, 3, 4], levels=(10,))

    def test_sandbox_grants_each_player_full_bans_picks_and_own_budget(self):
        for size in (3, 5):
            room, tokens = self.draft([3, 1, 3, 2], mode="full", size=size)
            state = room._bp_public_state()
            self.assert_public_order(room, state)
            self.assertTrue(all(s["round_index"] is None for s in state["draft_steps"]))
            self.assertEqual(state["pool_size"], len(hero_lookup()))
            self.assertEqual(state["step_count"], 8 * size)
            self.assertEqual(Counter(room._bp_sequence()), {
                (kind, slot): size for kind in ("ban", "pick") for slot in tokens
            })
            self.assertEqual(state["total_levels"], dict.fromkeys(tokens, 0))
            self.assertEqual([p["team_id"] for p in state["participants"]], [3, 1, 3, 2])
            self.assertFalse(room.bp_special_modes)

    def test_sandbox_skips_only_impossible_bans_and_resumes_with_full_picks(self):
        room, tokens = self.draft([1, 1, 2, 3], mode="full", level_cap=3)
        ones = [code for code, hero in hero_lookup().items() if int(hero["level"]) == 1]
        expected_bans = min(12, len(ones) - 12)
        resumed = False
        while room._bp_phase() == "draft":
            state = room._bp_public_state()
            self.assert_public_order(room, state)
            self.assertEqual(state["legal_levels"], [1])
            self.assertEqual(state["step_count"] + state["skipped_bans"], 24)
            if state["skipped_bans"] and not resumed:
                room = GameRoom.from_checkpoint_bytes(room.checkpoint_bytes())
                self.assertEqual(room._bp_public_state(), state)
                resumed = True
            room.bp_choose(tokens[state["current_team_id"]], ones.pop())
        self.assertEqual(room._bp_phase(), "review")
        self.assertEqual(len(room.bp_actions), 12 + expected_bans)
        self.assert_public_order(room, room._bp_public_state())
        self.assertEqual(room._bp_public_state()["skipped_bans"], 12 - expected_bans)
        self.assertEqual([len(room._bp_picks(slot)) for slot in tokens], [3] * 4)
        self.assertEqual(len({a["hero_code"] for a in room.bp_actions}), len(room.bp_actions))

    def test_sandbox_with_only_enough_heroes_to_pick_skips_human_and_ai_bans(self):
        known = hero_lookup()
        ones = [code for code, hero in known.items() if int(hero["level"]) == 1]
        with patch("wujiang.tactical.rooms.multiplayer.hero_lookup",
                   return_value={code: known[code] for code in ones[:12]}):
            room = GameRoom("AISKIP", mode="bp", seat_count=4)
            _, host = room.create_host("A")
            for slot in (2, 3, 4):
                room.set_seat_team(host, slot, slot)
                room.set_seat_controller(host, slot, "ai")
            room.set_bp_settings(host, team_size=3, level_cap=3, show_win_count=True, bp_format="full")
            room.set_ready(host, True)
            room.start_battle(host, require_confirmation=True)
            for _ in range(3):
                self.assertEqual(room._bp_sequence()[len(room.bp_actions)], ("pick", 1))
                room.bp_choose(host, room._bp_candidates("pick", 1)[0])
            self.assertEqual(room._bp_phase(), "review")
            self.assertEqual(room._bp_public_state()["skipped_bans"], 12)
            self.assertEqual(len(room.bp_actions), 12)
            self.assertEqual([room._bp_total_level(slot) for slot in room.seats], [3] * 4)
            self.assertFalse(room._bp_draft_feasible([], known={code: known[code] for code in ones[:11]}))

    def test_2v2_each_player_picks_keeps_heroes_and_gets_one_slot_per_pass(self):
        room, tokens = self.draft([3, 3, 1, 1], mode="full")
        known = hero_lookup()
        codes = iter(sorted(known, key=lambda c: int(known[c]["level"])))
        for kind, slot in room._bp_sequence():
            code = next(codes)
            teammate = {1: 2, 2: 1, 3: 4, 4: 3}[slot]
            with self.assertRaisesRegex(RoomError, "其他玩家"):
                room.bp_choose(tokens[teammate], code)
            if kind == "pick":
                for previous in room._bp_picks(teammate)[:1]:
                    with self.assertRaisesRegex(RoomError, "选走"):
                        room.bp_choose(tokens[slot], previous)
            room.bp_choose(tokens[slot], code)
        self.assertEqual(len(room.bp_actions), len({a["hero_code"] for a in room.bp_actions}))
        for slot in tokens:
            self.assertEqual(len(room._bp_picks(slot)), 3)
            self.assertLessEqual(room._bp_total_level(slot), room._bp_level_cap())
        for sample in room.bp_choice_samples:
            self.assertEqual(sample["team"], room.seats[room.bp_actions[sample["step"]]["team_id"]].team_id)
        self.assertCountEqual(json.loads(room._bp_context(1)[1]), room._bp_picks(1) + room._bp_picks(2))
        room.open_bp_assign(tokens[1])
        self.assertEqual(room._bp_public_state()["team_ai"], dict.fromkeys(tokens, True))
        with self.assertRaises(RoomError):
            room.set_bp_team_ai(tokens[1], 2, False)
        room.start_battle(tokens[1], require_confirmation=True)
        self.assertEqual(len(room.seats), 4)
        battle = room.battle
        owners = [battle.units[uid].owner_seat_id for uid in battle.turn_order_unit_ids]
        self.assertCountEqual(owners[:4], tokens.keys())
        self.assertEqual(owners, owners[:4] * 3)
        for slot in tokens:
            self.assertCountEqual(room.seats[slot].expanded_roster(), room._bp_picks(slot))
            self.assertTrue(room.seats[slot].ai_takeover)
        room.surrender(tokens[4])
        self.assertEqual(battle.winner, 3)
        self.assertEqual(room._bp_public_state()["wins"], {1: 0, 3: 1})
        room.restart_lobby(tokens[1])
        self.assertEqual(room.status, "bp")
        self.assertFalse(room.bp_actions)
        self.assertEqual(room._bp_participants(), (1, 2, 3, 4))
        self.assertEqual(room.bp_wins[3], 1)

    def test_ai_can_draft_for_fourth_faction_and_resume(self):
        room = GameRoom("FOUR", mode="bp", seat_count=4)
        _, host = room.create_host("A")
        for slot in (2, 3, 4):
            room.set_seat_team(host, slot, slot)
            room.set_seat_controller(host, slot, "ai")
        room.set_bp_settings(host, team_size=3, level_cap=15, show_win_count=True,
                             tier_pool=[10], tier_rounds=1)
        room.set_ready(host, True)
        room.start_battle(host, require_confirmation=True)
        room = GameRoom.from_checkpoint_bytes(room.checkpoint_bytes())
        self.assertEqual(room._bp_sequence()[len(room.bp_actions)], ("pick", 1))
        room.bp_choose(host, room._bp_candidates("pick", 1)[0])
        self.assertEqual(room._bp_phase(), "review")
        self.assertEqual(len(set(action["hero_code"] for action in room.bp_actions)), 4)
        self.assertEqual(room.bp_team_ai, {1: True, 2: True, 3: True, 4: True})
        self.assertEqual(room.bp_special_modes, ())

