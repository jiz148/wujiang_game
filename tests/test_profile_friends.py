"""Account-scoped friend requests exercised with an isolated SQLite database."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, mock
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.platform import api
from wujiang.platform.auth import AuthError, UserStore
from wujiang.platform.http import runtime
from wujiang.platform.http.context import RequestContext
from wujiang.platform.http.routing import resolve


class ProfileFriendsTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = UserStore(root / "accounts.sqlite3")
        self.enterContext(mock.patch.object(runtime, "AUTH_STORE", self.store))
        self.alice, self.ta = self.store.register("Alice", "testing-A")
        self.bob, self.tb = self.store.register("Bob Wang", "testing-B")
        self.carol, self.tc = self.store.register("查无此人", "testing-C")

    def call(self, token, *, status=200, **payload):
        method = "POST" if payload else "GET"
        handler = SimpleNamespace(headers={"Authorization": f"Bearer {token}"})
        context = RequestContext(handler, method, "/api/friends", payload=payload)
        with mock.patch.object(api, "json_response") as respond, mock.patch.object(runtime, "json_response", respond):
            resolve(method, context.path)(context)
            respond.assert_called_once()
            _, actual, body = respond.call_args.args
        self.assertEqual(actual, status, body)
        return body

    def test_friendship_is_mutual_only_after_acceptance_and_persists(self):
        self.call("expired", status=401)
        self.call("expired", action="request", username="Alice", status=401)
        outgoing = self.call(self.ta, action="request", username="  BoB   wang ", user_id=self.carol.user_id)
        self.assertFalse(outgoing["friends"])
        request = outgoing["outgoing"][0]
        self.assertEqual(set(request), {"id", "username", "since"})
        self.assertEqual(request["username"], "Bob Wang")
        self.assertEqual(self.call(self.tc), {"friends": [], "incoming": [], "outgoing": []})
        self.assertEqual(self.call(self.tb)["incoming"], [{**request, "username": "Alice"}])
        accepted = self.call(self.tb, action="accept", id=request["id"])
        self.assertFalse(accepted["incoming"])
        self.assertEqual(accepted["friends"][0]["username"], "Alice")
        self.assertFalse(self.call(self.ta)["outgoing"])
        reopened = UserStore(self.store.db_path)
        self.assertEqual(reopened.friends(self.alice.user_id)["friends"][0]["username"], "Bob Wang")
        self.call(self.tb, action="request", username="Alice", status=409)
        self.call(self.tb, action="decline", id=request["id"], status=409)
        self.call(self.ta, action="cancel", id=request["id"], status=409)
        self.call(self.tc, action="remove", id=request["id"], status=409)
        self.assertFalse(self.call(self.ta, action="remove", id=request["id"])["friends"])
        self.assertFalse(self.call(self.tb)["friends"])

    def test_only_recipient_can_accept_or_decline_and_stale_actions_have_no_effect(self):
        item = self.call(self.ta, action="request", username="Bob Wang")["outgoing"][0]
        for actor, action in ((self.ta, "accept"), (self.ta, "decline"), (self.tb, "cancel"),
                              (self.ta, "remove"), (self.tc, "accept"), (self.tc, "cancel")):
            self.call(actor, action=action, id=item["id"], status=409)
        self.call(self.ta, action="request", username="Bob Wang", status=409)
        self.call(self.tb, action="request", username="Alice", status=409)
        self.call(self.ta, action="cancel", id=item["id"])
        newer = self.call(self.ta, action="request", username="Bob Wang")["outgoing"][0]
        self.assertNotEqual(item["id"], newer["id"])
        self.call(self.tb, action="accept", id=item["id"], status=409)
        self.assertEqual(len(self.call(self.tb)["incoming"]), 1)
        self.call(self.tb, action="decline", id=newer["id"])
        self.assertFalse(self.call(self.ta)["outgoing"])

    def test_invalid_input_does_not_create_records(self):
        for name in ("Alice", "ALICE", "Missing", "", "a" * 33, 123):
            self.call(self.ta, action="request", username=name, status=400)
        for invalid in (None, True, "2", -1, 2**64):
            self.call(self.ta, action="accept", id=invalid, status=400)
        self.call(self.ta, action="unknown", id=1, status=400)
        self.assertFalse(self.call(self.ta)["outgoing"])

    def test_simultaneous_crossed_requests_still_require_confirmation(self):
        second = UserStore(self.store.db_path)

        def send(store, sender, recipient):
            try:
                store.friends(sender.user_id, command={"action": "request", "username": recipient.username})
                return 200
            except AuthError as exc:
                return exc.status

        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(send, self.store, self.alice, self.bob),
                     pool.submit(send, second, self.bob, self.alice)]
            self.assertCountEqual([future.result() for future in calls], [200, 409])
        self.assertFalse(self.call(self.ta)["friends"])
        self.assertEqual(sum(len(self.call(token)["incoming"]) for token in (self.ta, self.tb)), 1)

