"""Settings requests must not repaint another signed-in user's controls."""
import shutil
import subprocess
import unittest
from pathlib import Path


class RoomSettingsUiTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node for frontend events")
    def test_switching_accounts_discards_stale_reads_and_saves(self):
        script = r"""
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const source = readFileSync("./static/platform/settings.js", "utf8")
  .replace(/^import .*$/gm, "").replace("export function renderSettings", "function renderSettings");
const host = {id: 1}, guest = {id: 2};
const state = {homeFlow: "settings", screen: "draft", authUser: host};
const elements = new Map();
function element() {
  return {children: [], dataset: {}, classList: {toggle(){}, add(){}, remove(){}},
    querySelectorAll: () => [], addEventListener(name, fn) { this[name] = fn; },
    get childElementCount() {return this.children.length;}, append(item) {this.children.push(item);},
    replaceChildren() {this.children = [];}};
}
function $(id) {
  if (!elements.has(id)) elements.set(id, element());
  return elements.get(id);
}
globalThis.document = {createElement: element,
  querySelectorAll: selector => $(selector.split(" ")[0].slice(1)).children};
const pending = [];
const fetchJson = (url, options) => new Promise(resolve => pending.push({resolve, options}));
const renderSettings = new Function("$", "fetchJson", "state", "render", source + "\nreturn renderSettings;")(
  $, fetchJson, state, () => renderSettings());
const flush = () => new Promise(resolve => setImmediate(resolve));
const buttons = () => $("settings-ai").children;

renderSettings();
state.authUser = guest;
renderSettings();
pending[0].resolve({ai_mode: "full"});
await flush();
assert.equal(state.settings, null);
assert.ok(state.settingsBusy && buttons().every(b => b.disabled));
pending[1].resolve({ai_mode: "simple"});
await flush();
assert.equal(state.settings.ai_mode, "simple");
buttons().find(b => b.dataset.value === "model").click();
assert.deepEqual(JSON.parse(pending[2].options.body), {ai_mode: "model"});
state.authUser = {id: host.id};
renderSettings();
pending[3].resolve({ai_mode: "full"});
await flush();
pending[2].resolve({ai_mode: "model"});
await flush();
assert.equal(state.settings.ai_mode, "full");
assert.equal(state.settingsBusy, false);
assert.ok(buttons().every(b => !b.disabled));
"""
        subprocess.run(["node", "--input-type=module", "-e", script], check=True, timeout=5,
                       cwd=Path(__file__).resolve().parents[1])
