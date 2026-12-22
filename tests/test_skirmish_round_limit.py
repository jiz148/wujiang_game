"""Skirmish clocks count full cycles, including real turn-end actions and reactions."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.platform.app_settings import RoomSettings
from wujiang.platform.http import runtime
from wujiang.platform.match_history import MatchHistoryStore
from wujiang.tactical import api
from wujiang.tactical.engine.core import BattleFieldEffect, Position
from wujiang.tactical.heroes.first_five import MedusaSummon
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import RoomBattleEntry, create_battle, create_room_battle
from wujiang.tactical.rooms.ai import ai_enemy_view
from wujiang.tactical.rooms.history import record_finished_room_history
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomRegistry, battle_state_for_viewer


class LastPulse(BattleFieldEffect):
    def on_round_complete(self, battle):
        actor = battle.current_turn_unit()
        target = battle.hero_units(3 - actor.player_id)[0]
        battle.queue_area_damage_effect(actor=actor, cells=[target.position], display_name=self.name,
                                        attack_power=9, raw_damage=self.damage)


class SkirmishRoundLimitTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.history = MatchHistoryStore(folder / "history.db")
        self.enterContext(patch.object(runtime, "MATCH_HISTORY_STORE", self.history))

    @staticmethod
    def room(mode="classic", *, recording="off"):
        room = GameRoom("FIX030", mode=mode, room_settings=RoomSettings("full", recording, False))
        _, host = room.create_host("A", account_user_id=1)
        _, guest = room.join("B", account_user_id=2)
        if mode == "classic":
            room.set_roster(host, ["ellie"])
            room.set_roster(guest, ["ellie"])
        return room, {1: host, 2: guest}

    @staticmethod
    def battle(*counts, mode="classic"):
        return create_room_battle(entries_by_team={
            team: [RoomBattleEntry("ellie", team, team)] * count
            for team, count in enumerate(counts, 1) if count
        }, mode=mode)

    def test_whole_room_plays_sixty_turns_with_stable_clocks_and_history(self):
        room, tokens = self.room()
        room.start_battle(tokens[1])
        battle = room.battle
        for index in range(60):
            self.assertIsNone(battle.winner)
            self.assertEqual(battle.round_number, index // 2 + 1)
            if index in (0, 49, 50, 58, 59):
                view = room.serialize_state(tokens[1], advance_due=False)
                self.assertEqual(view["room"]["round_limit"], 30)
                self.assertFalse(view["room"]["hero_turn_limit"])
                public = view["battle"]
                self.assertEqual((public["round_limit"], public["rounds_remaining"]), (30, 30 - index // 2))
                self.assertEqual(public["turn_timeout_limit"], 0)
                self.assertIsNone(public["turn_timeout_winner"])
                if index >= 58:
                    self.assertEqual(len(public["turn_preview"]), 60 - index)
                    self.assertEqual(public["next_turn_unit_id"] is None, index == 59)
            room.perform_action(tokens[battle.active_player], {"type": "end_turn"})
        self.assertEqual((battle.win_reason_code, battle.round_number, battle.completed_turns), ("round_limit", 30, 60))
        self.assertEqual(room.status, "finished")
        self.assertEqual(battle.to_public_dict()["rounds_remaining"], 0)
        self.assertEqual(battle.projected_action_slots(4), [])
        self.assertFalse(any("第 31 轮" in line for line in battle.logs))
        self.assertTrue(record_finished_room_history(room))
        summary = self.history.profile(1)["matches"][0]["postgame"]
        self.assertEqual((summary["round_limit"], summary["round_number"]), (30, 30))
        self.assertEqual(summary["key_turns"][-1]["turn_index"], 60)
        self.assertEqual(summary["key_turns"][-1]["detail"], battle.win_reason_text)

    def test_bp_and_random_complete_full_cycles_even_with_uneven_rosters(self):
        for mode, counts in (("bp", (3, 3)), ("random", (1, 2))):
            battle = self.battle(*counts, mode=mode)
            for index in range(30 * sum(counts)):
                self.assertIsNone(battle.winner)
                self.assertEqual(battle.round_number, 1 + index // sum(counts))
                battle.end_turn()
            self.assertEqual(battle.win_reason_code, "round_limit")
            if mode == "random":
                self.assertEqual(battle.winner, 2)
        room, tokens = self.room("random")
        room.start_battle(tokens[1])
        self.assertEqual(room.battle.round_limit, 30)

    def test_only_the_tied_leaders_draw_and_only_when_the_round_is_over(self):
        battle = self.battle(1, 2, 2, 1)
        battle.surrender_team(4, "left")
        battle.round_number = 30
        with patch("wujiang.tactical.engine.core.random.choice", return_value=3) as draw:
            for _ in range(4):
                battle.end_turn()
            draw.assert_not_called()
            self.assertEqual(len(battle.projected_action_slots(5)), 1)
            battle.end_turn()
            draw.assert_called_once_with((2, 3))
        self.assertEqual((battle.winner, battle.win_reason_code), (3, "round_limit"))
        self.assertIn("绿队 2", battle.win_reason_text)
        self.assertNotIn("紫队", battle.win_reason_text)

    def test_count_only_living_on_board_bodies_not_hp_or_damage(self):
        battle = self.battle(1, 1)
        battle.round_number = 30
        battle.end_turn()
        lead = battle.hero_units(1)[0]
        foe = battle.hero_units(2)[0]
        lead.current_hp = 0.1
        battle.summary_events.append({"kind": "damage", "actor_player_id": 2, "target_player_id": 1, "amount": 300})
        battle.summon_unit(MedusaSummon(1), Position(3, 4), summoner=lead)
        battle.summon_unit(StandardCloneSummon(1, lead), Position(4, 4), summoner=lead)
        for x in (2, 3, 4):
            battle.summon_unit(MedusaSummon(2), Position(x, 5), summoner=foe)
        extra = [u for u in battle.all_units() if u.is_summon and u.player_id == 2]
        extra[0].banished = True
        extra[1].position = None
        extra[2].alive = False
        with patch("wujiang.tactical.engine.core.random.choice") as draw:
            battle.end_turn()
            draw.assert_not_called()
        self.assertEqual(battle.winner, 1)
        self.assertIn("红队 3、蓝队 1", battle.win_reason_text)

    def test_extra_turn_precedes_dead_final_slot_and_does_not_start_a_new_round(self):
        battle = self.battle(2, 2)
        battle.round_number = 30
        battle.units[battle.turn_order_unit_ids[-1]].alive = False
        battle.cleanup_dead_units()
        battle.end_turn()
        battle.end_turn()
        extra = battle.turn_order_unit_ids[0]
        battle._pending_exclusive_turn_unit_id = extra
        view = battle_state_for_viewer(battle, None)
        self.assertEqual(len(view["turn_preview"]), 2)
        self.assertEqual(view["next_turn_unit_id"], extra)
        battle.end_turn()
        self.assertEqual((battle.current_turn_unit().unit_id, battle.round_number), (extra, 30))
        self.assertIsNone(battle.winner)
        self.assertEqual(battle.projected_action_slots(5), [(extra, True)])
        battle.end_turn()
        self.assertEqual((battle.completed_turns, battle.round_number, battle.win_reason_code), (4, 30, "round_limit"))

    def test_round_end_chain_can_still_decide_elimination(self):
        for amount, reason in ((0.25, "round_limit"), (1, "elimination")):
            battle = self.battle(1, 1)
            battle.round_number = 30
            battle.end_turn()
            pulse = LastPulse("末轮伤害")
            pulse.damage = amount
            battle.add_field_effect(pulse)
            battle.perform_action({"type": "end_turn"})
            self.assertIsNotNone(battle.pending_chain)
            self.assertIsNone(battle.winner)
            battle.perform_action({"type": "chain_skip"})
            self.assertIsNone(battle.pending_chain)
            self.assertEqual((battle.win_reason_code, battle.round_number), (reason, 30))
            self.assertEqual(sum(e["kind"] == "match_end" for e in battle.summary_events), 1)

    def test_handoff_within_last_slot_finishes_before_counting_survivors(self):
        battle = self.battle(1, 1)
        battle.round_number = 30
        battle.end_turn()
        first, last = (battle.units[uid] for uid in battle.turn_order_unit_ids)
        summon = MedusaSummon(last.player_id)
        battle.summon_unit(summon, Position(3, 4), summoner=last)
        battle.transfer_unit_control(summon, first)
        battle.end_turn()
        self.assertIsNone(battle.winner)
        self.assertEqual((battle.active_player, battle.completed_turns), (first.player_id, 1))
        self.assertEqual(battle.projected_action_slots(5), [(last.unit_id, False)])
        battle.end_turn()
        self.assertEqual((battle.winner, battle.completed_turns), (first.player_id, 2))

    def test_standalone_campaign_custom_limits_and_ai_view(self):
        self.assertEqual(create_battle("ellie", "bard").turn_timeout_limit, 200)
        battle = self.battle(1, 1)
        with ai_enemy_view(battle, battle.active_player):
            self.assertEqual((battle.turn_timeout_limit, battle.round_limit), (0, 30))
        self.assertEqual((battle.turn_timeout_limit, battle.round_limit), (0, 30))
        for kind, limit in (("strategy_campaign", 50), ("strategy_campaign", 200), ("custom", 50), ("custom", 9)):
            room, _, _ = RoomRegistry().create_preconfigured_battle_room(
                host_name="A", opponent_name="B", player1_roster=["ellie"], player2_roster=["ellie"],
                hero_turn_limit=limit, turn_limit_winner=2, experience_kind=kind, start_immediately=False)
            restored = GameRoom.from_checkpoint_bytes(room.checkpoint_bytes())
            restored.start_battle(restored.seats[1].token)
            battle = restored.battle
            self.assertEqual((battle.turn_timeout_limit, battle.round_limit), (limit, 0))
            battle.completed_turns = limit - 1
            battle.end_turn()
            self.assertEqual((battle.win_reason_code, battle.winner), ("turn_limit", 2))

    def test_old_room_finishes_under_old_clock_then_migrates_on_rematch(self):
        room, tokens = self.room()
        room.start_battle(tokens[1])
        del room.round_limit
        del room.battle.round_limit
        room.hero_turn_limit = room.battle.turn_timeout_limit = 50
        room.turn_limit_winner = room.battle.turn_timeout_winner = 2
        room.battle.completed_turns = 49
        restored = GameRoom.from_checkpoint_bytes(room.checkpoint_bytes())
        info = restored.serialize_state(tokens[1], advance_due=False)
        self.assertEqual((info["room"]["hero_turn_limit"], info["room"]["round_limit"]), (50, 0))
        restored.perform_action(tokens[restored.battle.active_player], {"type": "end_turn"})
        self.assertEqual((restored.battle.winner, restored.battle.win_reason_code), (2, "turn_limit"))
        restored.restart_lobby(tokens[1])
        self.assertEqual(restored.serialize_summary()["round_limit"], 30)
        restored.start_battle(tokens[1])
        self.assertEqual((restored.battle.turn_timeout_limit, restored.battle.round_limit), (0, 30))

    def test_empty_final_board_preserves_last_visible_units_but_not_the_old_clock(self):
        room, tokens = self.room(recording="full")
        room.start_battle(tokens[1])
        battle = room.battle
        battle.fast_ai_simulation = True
        battle.round_number = 30
        battle.completed_turns = 60
        for unit in battle.all_units():
            unit.position = None
        battle._finish_at_round_limit()
        frame = room.replay.steps[-1]
        for view in (frame.omniscient_battle, frame.spectator_battle, *frame.seat_views.values()):
            self.assertEqual((view["round_limit"], view["round_number"], view["rounds_remaining"]), (30, 30, 0))
            self.assertEqual(view["winner"], battle.winner)
            self.assertEqual(view["win_reason_text"], battle.win_reason_text)
            self.assertIsNone(view["next_turn_unit_id"])
            self.assertTrue(all(unit["position"] for unit in view["units"]))

    def test_legacy_api_entry_uses_round_clock(self):
        ctx = SimpleNamespace(handler=None, payload={"player1": "ellie", "player2": "bard"})
        with patch.object(api.SESSION, "battle", None), patch.object(api, "json_response"):
            api.post_new_game(ctx)
            battle = api.SESSION.battle
            self.assertEqual((battle.turn_timeout_limit, battle.round_limit), (0, 30))
