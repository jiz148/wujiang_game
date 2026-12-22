"""Account defaults and room isolation without a live HTTP server."""
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.platform import api, app_settings
from wujiang.platform.auth import UserStore
from wujiang.platform.http import runtime
from wujiang.platform.http.context import RequestContext
from wujiang.tactical import api as tactical_api
from wujiang.tactical.rooms import ai_router
from wujiang.tactical.rooms.autochess import ChessMatch, ChessPiece
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomRegistry


class RoomSettingsTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {
            "WUJIANG_SETTINGS_PATH": str(root / "defaults.json"),
            "WUJIANG_AUTOCHESS_DIR": str(root / "autochess"),
            "WUJIANG_AI_MODE": "",
            "WUJIANG_SIMPLE_AI": "",
            "WUJIANG_AUTOCHESS_REPLAY": "",
            "WUJIANG_REPLAY_RECORDING": "",
        }))
        self.enterContext(mock.patch.object(app_settings, "_CACHE", None))
        self.enterContext(mock.patch.object(app_settings, "_CACHE_PATH", ""))
        self.users = UserStore(root / "accounts.db")
        self.enterContext(mock.patch.object(runtime, "AUTH_STORE", self.users))
        self.rooms = RoomRegistry()
        self.enterContext(mock.patch.object(tactical_api, "ROOMS", self.rooms))
        self.enterContext(mock.patch.object(tactical_api, "request_base_url", return_value=None))
        self.host, self.token = self.users.register("host", "room-testing")
        self.guest, self.other_token = self.users.register("guest", "room-testing")

    def settings(self, token, patch=None, *, status=200):
        handler = SimpleNamespace(headers={"Authorization": f"Bearer {token}"})
        context = RequestContext(handler, "GET" if patch is None else "POST", "/api/settings",
                                 payload=patch or {})
        with mock.patch.object(api, "json_response") as response, mock.patch.object(runtime, "json_response", response):
            (api.get_settings if patch is None else api.post_settings)(context)
        response.assert_called_once()
        _, actual, result = response.call_args.args
        self.assertEqual(actual, status, result)
        return result

    def create(self, user, mode="bp", endpoint=tactical_api.post_rooms_create):
        context = RequestContext(SimpleNamespace(headers={}), "POST", "/api/rooms/create",
                                 payload={"mode": mode, "ai_mode": "model", "account_user_id": self.guest.user_id},
                                 auth_user=user)
        with mock.patch.object(tactical_api, "json_response") as response:
            endpoint(context)
        _, status, result = response.call_args.args
        self.assertEqual(status, 200, result.get("error"))
        return self.rooms.get_room(result["room"]["room_id"]), result["player_token"]

    def test_authenticated_changes_are_private_persistent_and_partial(self):
        defaults = app_settings.update_settings({"ai_mode": "tendency", "replay_recording": "actions"})
        original = app_settings.settings_path().read_bytes()
        self.settings("invalid", {"ai_mode": "simple"}, status=401)
        saved = self.settings(self.token, {"simple_ai": True, "user_id": self.guest.user_id,
                                          "session_token": self.other_token})
        self.assertEqual(saved["ai_mode"], "simple")
        self.assertTrue(saved["simple_ai"])
        self.assertEqual(saved["replay_recording"], "actions")
        self.settings(self.token, {"ai_mode": "invalid", "autochess_replay": True}, status=400)
        self.assertEqual(self.settings(self.token), saved)
        self.assertEqual(self.settings(self.other_token), defaults)
        self.assertEqual(app_settings.settings_path().read_bytes(), original)
        self.assertIs(ai_router._picker(), ai_router.tendency)
        app_settings.update_settings({"replay_recording": "off"})
        other_store = UserStore(self.users.db_path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            updates = [pool.submit(store.room_settings, self.host.user_id, patch=patch)
                       for store, patch in [(self.users, {"autochess_replay": True}), (other_store, {"ai_mode": "model"})]]
            for update in updates:
                update.result()
        self.assertEqual(other_store.room_settings(self.host.user_id).to_public_dict(), {
            "ai_mode": "model", "simple_ai": False, "replay_recording": "off", "autochess_replay": True,
        })

    def test_player_rooms_use_shared_defaults_despite_legacy_account_preferences(self):
        expected = dict(ai_mode="full", simple_ai=False, replay_recording="off", autochess_replay=False)
        self.settings(self.token, {"ai_mode": "simple", "replay_recording": "full", "autochess_replay": True})
        first, host_token = self.create(self.host)
        _, guest_token = first.join("guest", account_user_id=self.guest.user_id)
        self.settings(self.other_token, {"ai_mode": "model", "replay_recording": "actions"})
        saved = self.settings(self.token, {"ai_mode": "tendency", "replay_recording": "full"})
        for viewer in (host_token, guest_token, None):
            self.assertEqual(first.serialize_state(viewer)["room"]["room_settings"], expected)
        self.assertEqual(first._replay_mode(), "off")
        for user, mode in ((self.host, "classic"), (self.guest, "random"), (self.host, "autochess")):
            with self.subTest(mode=mode):
                room, _ = self.create(user, mode)
                self.assertEqual(room.room_settings.to_public_dict(), expected)
        self.assertEqual(self.settings(self.token), saved)
        self.assertFalse(app_settings.settings_path().exists())

    def test_runtime_overrides_and_preconfigured_creation(self):
        self.settings(self.token, {"ai_mode": "simple", "replay_recording": "full", "autochess_replay": True})
        with mock.patch.dict(os.environ, WUJIANG_AI_MODE="tendency", WUJIANG_AUTOCHESS_REPLAY="0",
                             WUJIANG_REPLAY_RECORDING="actions"):
            expected = self.settings(self.token)
            self.assertEqual(expected, dict(ai_mode="tendency", simple_ai=False, replay_recording="actions",
                                            autochess_replay=False))
            overridden, _ = self.create(self.host)
        self.assertEqual(overridden.room_settings.to_public_dict(), expected)
        expected = dict(ai_mode="full", simple_ai=False, replay_recording="off", autochess_replay=False)
        with mock.patch.object(GameRoom, "resolve_ai_until_human_input", return_value=0):
            quick, _ = self.create(self.host, endpoint=tactical_api.post_rooms_quick_ai_start)
            tutorial, _ = self.create(self.host, endpoint=tactical_api.post_rooms_tutorial_start)
        self.settings(self.token, {"replay_recording": "actions"})
        for room in (quick, tutorial):
            self.assertEqual(room.room_settings.to_public_dict(), expected)
            room._record_replay_step("turn_end")
            self.assertEqual(room.replay.step_count, 0)
        self.assertEqual(self.settings(self.token)["ai_mode"], "simple")
        with mock.patch.dict(os.environ, WUJIANG_SIMPLE_AI="0"):
            self.assertEqual(self.settings(self.token)["ai_mode"], "full")

    def test_workers_and_chess_subgames_use_the_saved_room_after_restore(self):
        with mock.patch.dict(os.environ, WUJIANG_AI_MODE="simple", WUJIANG_AUTOCHESS_REPLAY="1",
                             WUJIANG_REPLAY_RECORDING="full"):
            original, token = self.create(self.host)
        original.set_mode(token, "autochess")
        restored = GameRoom.from_checkpoint_bytes(original.checkpoint_bytes())
        for viewer in (token, None):
            state = restored.serialize_state(viewer, advance_chess=False)
            self.assertEqual(state["room"]["room_settings"], original.room_settings.to_public_dict())
        with mock.patch.dict(os.environ, WUJIANG_REPLAY_RECORDING="full"):
            other, _ = self.create(self.host, "autochess")
        with mock.patch.dict(os.environ, WUJIANG_AI_MODE="model", WUJIANG_AUTOCHESS_REPLAY="1"):
            disabled, _ = self.create(self.host, "autochess")
        app_settings.update_settings({"ai_mode": "tendency", "replay_recording": "off"})

        def create_match(room):
            chess = room.autochess
            chess.start()
            for seat in (1, 2):
                chess.players[seat].pieces.append(ChessPiece(f"p{seat}", "ellie", x=0, y=1))
            return chess._create_match_battle(ChessMatch(1, 2))

        with ThreadPoolExecutor(max_workers=1) as worker:
            recorded, quiet, off = worker.map(create_match, (restored, other, disabled))
            self.assertIs(recorded.room_settings, restored.room_settings)
            self.assertGreaterEqual(recorded.replay.step_count, 1)
            self.assertIsNone(quiet.replay)
            self.assertIsNone(off.replay)
            with mock.patch.object(ai_router.simple_ai, "choose_turn_bundle_action") as simple, \
                    mock.patch.object(ai_router.detailed, "choose_turn_bundle_action") as full, \
                    mock.patch.object(ai_router, "ai_decision_mode", side_effect=AssertionError("global fallback")):
                simple.return_value = ({"type": "test_simple"}, None)
                full.return_value = ({"type": "test_full"}, None)
                decisions = list(worker.map(lambda r: r._next_ai_planned_action()[0]["type"], (recorded, quiet)))
                self.assertEqual(decisions, ["test_simple", "test_full"])

    def test_legacy_checkpoint_gets_operator_defaults_once(self):
        legacy = GameRoom("ABC234", mode="autochess")
        del legacy.room_settings
        del legacy.autochess.room_settings
        app_settings.update_settings({"ai_mode": "model", "replay_recording": "actions"})
        restored = GameRoom.from_checkpoint_bytes(legacy.checkpoint_bytes())
        app_settings.update_settings({"ai_mode": "full", "replay_recording": "off"})
        self.assertIs(restored.room_settings, restored.autochess.room_settings)
        self.assertEqual(restored.room_settings.ai_mode, "model")
        self.assertEqual(restored._replay_mode(), "actions")
        self.assertEqual(restored.serialize_state(advance_chess=False)["room"]["room_settings"],
                         restored.room_settings.to_public_dict())

    def test_overlapping_pickers_and_failed_calls_restore_the_worker_default(self):
        app_settings.update_settings({"ai_mode": "model"})
        rooms = [GameRoom("ABC234", room_settings=app_settings.RoomSettings.resolve({"ai_mode": mode}))
                 for mode in ("simple", "tendency")]
        ready = threading.Barrier(2, timeout=2)

        def inspect_picker(_battle):
            ready.wait()
            selected = ai_router._picker()
            ready.wait()
            return selected

        def choose(room):
            selected = ai_router.choose_for_room(room, inspect_picker)
            with self.assertRaisesRegex(RuntimeError, "failed"):
                ai_router.choose_for_room(room, mock.Mock(side_effect=RuntimeError("failed")))
            return selected, ai_router._picker()

        with ThreadPoolExecutor(max_workers=2) as worker:
            self.assertEqual(list(worker.map(choose, rooms)), [
                (ai_router.simple_ai, ai_router.model_ai), (ai_router.tendency, ai_router.model_ai),
            ])
