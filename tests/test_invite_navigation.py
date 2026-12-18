"""Use the shipped routing, identity and authentication modules without a server."""

from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class InviteNavigationTests(unittest.TestCase):
    def run_browser_logic(self, script):
        setup = """
import assert from 'node:assert/strict';
globalThis.document = {querySelector: () => null, addEventListener() {}};
globalThis.window = {location: new URL('https://example.invalid/?room=ab12cd'), addEventListener() {}};
globalThis.history = {replaceState(_state, _title, url) { window.location = url; }};
function storage() {
  const data = new Map();
  return {getItem: key => data.get(key), setItem: (key,v) => data.set(key,v), removeItem: key => data.delete(key)};
}
globalThis.localStorage = storage();
globalThis.sessionStorage = storage();
globalThis.fetch = () => assert.fail('Unexpected network request');
const {state,ui,AUTH_TOKEN_KEY} = await import('./static/core/state.js');
const {syncScreen,setScreen} = await import('./static/core/ui.js');
const {roomQueryId} = await import('./static/core/net.js');
const session = await import('./static/tactical/session.js');
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", setup + script],
            cwd=Path(__file__).resolve().parents[1],
            timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pre_login_and_signed_in_invitations_survive_polls(self):
        self.run_browser_logic("""
for (const mode of ['bp','autochess']) {
  for (const screen of ['gate','draft']) {
    window.location = new URL('https://example.invalid/?room=ab12cd');
    Object.assign(state, {screen, homeFlow:'', modePickerOpen:true, room:null});
    if (screen === 'gate') syncScreen(); // 登录成功时房间数据可能还没到。
    state.room = {room_id:'AB12CD', mode, status:'lobby', autochess:{phase:'lobby'}};
    syncScreen();
    syncScreen();
    assert.equal(roomQueryId(), 'AB12CD');
    assert.equal(window.location.hash, '#skirmish');
    assert.equal(state.screen, 'draft');
    assert.equal(state.homeFlow, 'skirmish');
    assert.equal(state.modePickerOpen, false);
    session.leaveRoomView();
    setScreen('menu', {renderAfter:false});
    syncScreen();
    assert.equal(roomQueryId(), '');
    assert.equal(state.screen, 'menu');
  }
}
""")

    def test_return_and_new_room_do_not_carry_the_previous_identity_or_pending_action(self):
        self.run_browser_logic("""
session.saveStoredIdentity('AB12CD', 'first', '甲');
session.saveStoredIdentity('DE34FG', 'second', '乙');
session.syncIdentityFromUrl();
assert.equal(state.playerToken, 'first');
state.room = {room_id:'AB12CD'};
Object.assign(state, {connectionLostAt:1, reconnectedAt:2, battleSubmitting:true, reconcilingAction:true});
ui.lastLobbyRenderSignature = 'stale';
window.location = new URL('https://example.invalid/?room=DE34FG');
session.syncIdentityFromUrl();
assert.equal(state.playerToken, 'second');
assert.equal(state.room, null);
assert.equal(ui.lastLobbyRenderSignature, '');
assert.deepEqual([state.connectionLostAt, state.reconnectedAt, state.battleSubmitting, state.reconcilingAction],
                 [0, 0, false, false]);
state.homeFlow = 'skirmish';
session.resetRoomSession();
assert.equal(session.loadStoredIdentity('AB12CD').token, 'first');
assert.equal(session.loadStoredIdentity('DE34FG').token, '');
assert.equal(roomQueryId(), '');
assert.equal(state.screen, 'draft');
""")

    def test_temporary_auth_failure_keeps_credentials_and_401_keeps_invite(self):
        self.run_browser_logic("""
const {refreshAuthSession} = await import('./static/platform/home.js');
state.authToken = 'saved';
localStorage.setItem(AUTH_TOKEN_KEY, state.authToken);
let status = 503;
globalThis.fetch = async path => {
  assert.equal(path, '/api/auth/me');
  return {ok:false, status, text:async () => JSON.stringify({error:'failed'})};
};
await assert.rejects(refreshAuthSession(), error => error.status === 503);
assert.equal(state.authToken, 'saved');
assert.equal(localStorage.getItem(AUTH_TOKEN_KEY), 'saved');
status = 401;
await refreshAuthSession();
assert.equal(state.authToken, '');
assert(!localStorage.getItem(AUTH_TOKEN_KEY));
assert.equal(roomQueryId(), 'AB12CD');
""")

    def test_copy_prefers_public_url_and_expands_same_origin_path(self):
        self.run_browser_logic("""
const {copyInviteLink} = await import('./static/tactical/room-api.js');
const copied = [];
document.getElementById = () => null;
Object.defineProperty(globalThis, 'navigator', {value:{clipboard:{writeText:async url=>copied.push(url)}}});
window.location = new URL('http://127.0.0.1:8000/?room=AB12CD#skirmish');
state.room = {invite_path:'/?room=AB12CD', invite_url:'https://public.invalid/?room=AB12CD'};
await copyInviteLink();
window.location = new URL('https://play.invalid/?room=AB12CD#skirmish');
delete state.room.invite_url;
await copyInviteLink();
assert.deepEqual(copied, ['https://public.invalid/?room=AB12CD', 'https://play.invalid/?room=AB12CD']);
""")
