"""用自走棋与公共弹窗的实际事件处理器验证强制结算，全程不访问服务器。"""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "requires Node for frontend events")
class ChessRoundFinishTests(unittest.TestCase):
    def test_host_confirms_only_the_displayed_unfinished_boards(self):
        script = r"""
import assert from 'node:assert/strict';

function element() {
  return {
    children: [], handlers: {}, dataset: {}, className: '', style: {setProperty() {}},
    classList: {add() {}, toggle() {}, contains() {return false;}},
    append(...items) {this.children.push(...items);},
    replaceChildren() {this.children = [];},
    get firstElementChild() {return this.children[0];},
    addEventListener(type, fn) {this.handlers[type] = fn;},
    removeEventListener(type) {delete this.handlers[type];},
    setAttribute(k, v) {this[k] = v;}, removeAttribute(k) {delete this[k];},
    focus() {document.activeElement = this;},
    remove() {document.body.children = document.body.children.filter(child => child !== this);},
    querySelector() {return null;}, closest() {return this;}, contains() {return false;},
  };
}
const panel = element();
globalThis.document = {...element(), createElement: element, body: element(),
  getElementById: id => id === 'autochess-panel' ? panel : null};
globalThis.window = {setInterval() {}, setTimeout() {}, clearTimeout() {}, addEventListener() {},
  requestAnimationFrame(fn) {fn();}};
const sent = [];
globalThis.setTimeout = () => 0;
globalThis.fetch = (url, options) => {
  sent.push([url, options.method, JSON.parse(options.body)]);
  return new Promise(() => {}); // 请求返回前继续轮询，验证不会重复提交。
};
const {state} = await import('./static/core/state.js');
const {bindAutoChessEvents, renderAutoChessPanel: render} = await import('./static/tactical/autochess-ui.js');
const chess = {phase: 'battle', round: 4, viewer_id: 1, players: [{seat_id: 1, level: 1, pieces: []}],
  config: {level_costs: [5]}, matches: [
  {index: 0, left: 1, right: 2, result: null},
  {index: 1, left: 3, right: 4, result: {winner: 1}},
  {index: 2, left: 5, right: 3, result: null, mirror: true},
]};
Object.assign(state, {screen: 'autochess', playerToken: 'host', room: {
  room_id: 'A1', mode: 'autochess', autochess: chess, viewer_is_host: true,
}});
const nodes = el => [el, ...(el.children || []).flatMap(nodes)];
const find = id => nodes(panel).find(n => n.id === id);
const end = () => nodes(panel).find(n => n.dataset?.chessAction === 'force_finish_round');
const open = () => panel.handlers.click({target: end()});
const card = () => document.body.firstElementChild.firstElementChild;
const choose = label => nodes(card()).find(n => n.textContent === label).handlers.click();
bindAutoChessEvents();
render();
await panel.handlers.click({target: nodes(panel).find(n => n.dataset?.tab === 'more')});
assert.match(find('chess-finish-scope').textContent, /第 4 回合.*2 个棋盘未结束/);
const rules = find('chess-finish-rules').textContent;
assert.match(rules, /场上存活单位.*数量差扣血.*随机判胜.*扣 1 血.*镜像.*本体不扣血/);
assert.equal(end()['aria-describedby'], 'chess-finish-scope chess-finish-rules');
state.room.viewer_is_host = false;
render();
assert.ok(end().disabled);
state.room.viewer_is_host = true;
state.connectionLostAt = 1;
render();
assert.ok(end().disabled);
state.connectionLostAt = 0;
render();
assert.ok(!end().disabled);
const active = chess.matches;
chess.matches = [active[1]];
render();
assert.ok(end().disabled);
assert.match(find('chess-finish-scope').textContent, /0 个棋盘未结束/);
chess.matches = active;
render();

let response = open();
assert.equal(card().role, 'alertdialog');
assert.match(card().children[0].textContent, /第 4 回合/);
assert.match(card().children[1].textContent, /2 个未结束的棋盘/);
assert.ok(card().children[1].textContent.includes(rules));
assert.equal(document.activeElement.textContent, '取消');
choose('取消');
await response;
response = open();
document.handlers.keydown({key: 'Escape', stopPropagation() {}});
await response;

for (const change of [
  () => {state.connectionLostAt = 2;},
  () => {state.reconnectedAt = 3;},
  () => {state.room.viewer_is_host = false;},
  () => {state.room.room_id = 'B2';},
  () => {state.screen = 'draft';},
  () => {state.playerToken = 'other';},
  () => {state.room.autochess.phase = 'preparation';},
  () => {state.room.autochess.round++;},
  () => {state.room.autochess.matches[0].right = 4;},
  () => {state.room.autochess.matches[0].result = {winner: 1};},
]) {
  const room = structuredClone(state.room);
  response = open();
  change();
  choose('确认结算');
  await response;
  Object.assign(state, {room, screen: 'autochess', playerToken: 'host', connectionLostAt: 0, reconnectedAt: 0});
  render();
}
assert.deepEqual(sent, []);

open();
state.room.autochess.matches[0].battle = {round_number: 2, round_limit: 30, rounds_remaining: 29};
render();
const counter = nodes(panel).find(n => n.className === 'chess-round-counter');
assert.equal(counter.dataset.roundLimit, '30');
assert.match(counter.dataset.chessVerdict, /场上存活单位.*数量差扣血.*随机判胜.*扣 1 血/);
assert.doesNotMatch(counter.dataset.chessVerdict, /镜像/);
assert(!counter.title);
choose('确认结算');
await Promise.resolve();
assert.equal(panel['aria-busy'], 'true');
state.room.autochess.matches[0].battle.round_number++;
render();
await open();
assert.deepEqual(sent, [['/api/rooms/autochess/action', 'POST',
  {room_id: 'A1', player_token: 'host', action: 'force_finish_round'}]]);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
