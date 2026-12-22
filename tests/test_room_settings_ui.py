"""The settings page only edits preferences stored on this device."""
import shutil
import subprocess
import unittest
from pathlib import Path


class RoomSettingsUiTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node for frontend events")
    def test_settings_keep_local_controls_and_do_not_load_account_preferences(self):
        script = r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {state} from "./static/core/state.js";
import "./static/tactical/battle-feedback.js";

const html = readFileSync("./static/index.html", "utf8");
const panel = html.match(/<section id="settings-panel"[\s\S]*?<\/section>/)[0];
assert.doesNotMatch(panel, /settings-(?:replay|chess-replay|ai)|本场回看|AI 决策/);
const controls = [...panel.matchAll(/<button[^>]* id="([^"]+)"/g)].map(m => m[1]);
assert.deepEqual(controls.sort(), ["settings-contrast","settings-motion","settings-sound","settings-speed"]);

const nodes = new Map(["settings-panel", ...controls].map(id => [id, {
  classList: {toggle(key, enabled) {this[key] = enabled;}},
  setAttribute(name, value) {this[name] = value;},
  addEventListener(type, handler) {this[type] = handler;}
}]));
const $ = id => nodes.get(id) || null;
const requests = [];
globalThis.fetch = async url => { requests.push(url); throw Error("unexpected settings request"); };
globalThis.window = {addEventListener(){}, setInterval(){}, location:{search:""}};
globalThis.document = {addEventListener(){}, getElementById:$, querySelector:()=>null};
const saved = new Map();
globalThis.localStorage = globalThis.sessionStorage = {
  getItem: key => saved.get(key) ?? null,
  setItem: (key, value) => saved.set(key, value)
};
const {bindLobbyControls} = await import("./static/platform/menu.js");
const {renderHomeFlow} = await import("./static/platform/home.js");
const feedback = globalThis.WujiangBattleFeedback;
feedback.initialize();
bindLobbyControls();
Object.assign(state, {homeFlow:"settings", screen:"draft", authUser:{id:1}, room:null});
renderHomeFlow();
assert.equal($("settings-panel").classList.hidden, false);
for (const id of controls) $(id).click();
feedback.initialize();
assert.deepEqual(feedback.preferences(), {
  sound:true, colorblind:true, motion:"reduce", speed:1.5, combatFeed:true
});
state.authUser = {id:2};
renderHomeFlow();
assert.equal($("settings-speed").textContent, "动画 1.5×");
state.room = {room_id:"A"};
renderHomeFlow();
assert.equal($("settings-panel").classList.hidden, true);
assert.deepEqual(requests, []);
"""
        subprocess.run(["node", "--input-type=module", "-e", script], check=True, timeout=6,
                       cwd=Path(__file__).resolve().parents[1])
