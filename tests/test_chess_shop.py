"""自走棋商店的预览、强化与扣费边界。使用真实前端事件，无服务器。"""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "requires Node for frontend events")
class AutoChessShopTests(unittest.TestCase):
    def test_preview_and_purchase_follow_the_current_shop_and_lineup(self):
        script = r"""
import assert from 'node:assert/strict';

function element() {
  const el = {
    children: [], handlers: {}, dataset: {}, style: {setProperty() {}},
    append(...items) {this.children.push(...items);},
    replaceChildren(...items) {this.children = items;},
    get firstElementChild() {return this.children[0];},
    addEventListener(type, fn) {this.handlers[type] = fn;},
    setAttribute(key, value) {this[key] = value;}, removeAttribute(key) {delete this[key];},
    querySelector() {return null;}, closest() {return this;}, contains() {return false;},
  };
  el.classList = {add(name) {el.className += ' ' + name;}, toggle() {}, contains() {return false;}};
  return el;
}
const panel = element();
globalThis.document = {...element(), createElement: element, body: element(),
  getElementById: id => id === 'autochess-panel' ? panel : null};
globalThis.window = {setInterval() {}, setTimeout() {}, clearTimeout() {}, addEventListener() {}};
const media = {matches: true};
globalThis.matchMedia = () => media;
const requests = [];
globalThis.setTimeout = () => 0;
globalThis.fetch = (url, options) => {
  requests.push(JSON.parse(options.body));
  return new Promise(() => {});
};
const {state} = await import('./static/core/state.js');
const {bindAutoChessEvents, renderAutoChessPanel: render} = await import('./static/tactical/autochess-ui.js');
const me = {seat_id: 1, gold: 7, level: 1, budget_used: 5, budget: 6, pieces: [],
  shop: [{slot: 0, code: 'a', name: '甲', level: 3, cost: 3}, {slot: 1},
         {slot: 2, code: 'b', name: '乙', level: 1, cost: 1}],
  synergies: [{name: '勇者', category: 'role', count: 2}, {name: '风', category: 'attribute', count: 5}]};
const chess = {phase: 'preparation', round: 2, viewer_id: 1, players: [me], matches: [],
  config: {level_costs: [5], bench_capacity: 1}, hero_previews: {
    a: {name: '甲', role: '勇者', attribute: '风', raw_skill_text: '技能说明', synergies: [
      {name: '勇者', category: 'role', category_name: '职业', first: '初阶', second: '高阶'},
      {name: '风', category: 'attribute', category_name: '属性', first: '初阶', second: '高阶'}]},
    b: {name: '乙', raw_skill_text: '另一技能'},
  }};
Object.assign(state, {screen: 'autochess', playerToken: 'p', room: {room_id: 'R', mode: 'autochess', autochess: chess}});
const nodes = el => [el, ...(el.children || []).flatMap(nodes)];
const find = name => nodes(panel).find(n => n.className?.split(' ').includes(name));
const action = name => nodes(panel).find(n => n.dataset?.chessAction === name);
const click = target => panel.handlers.click({target});
const read = () => nodes(find('chess-shop-preview')).map(n => n.textContent).join(' ');
bindAutoChessEvents();
render();
await click(action('toggle-dock'));
await click(action('shop-preview'));
assert.match(read(), /买入后进入后备席.*上阵预算 5 → 8\/6.*还差 2 点/);
assert.match(read(), /2→3\/3.*激活.*5→6\/6.*激活.*技能说明.*初阶.*高阶/);
assert.ok(!action('buy').disabled); // 预算不足只影响布阵。
await click(nodes(panel).find(n => n.dataset?.delta === '1' && n.dataset.chessAction === 'shop-preview'));
assert.equal(action('buy').dataset.slot, '2');
assert.match(read(), /另一技能/);
await click(action('shop-back'));
assert.ok(!find('chess-shop-preview'));
me.gold = 0;
render();
await click(action('shop-preview'));
assert.match(read(), /还差3金/);
assert.ok(action('buy').disabled);
me.gold = 7;
const owned = {id: 'own', code: 'b', name: '乙', x: null, y: null, level: 1, star: 1};
me.pieces.push(owned);
render();
assert.ok(action('buy').disabled);
assert.match(read(), /后备席已满/);
owned.code = 'a';
owned.level = 3;
render();
assert.ok(!action('buy').disabled);
assert.equal(action('buy').dataset.pieceId, 'own');
assert.match(read(), /后备席 ★1 → ★2.*上阵预算 5 → 8\/6/);
Object.assign(owned, {x: 1, y: 2, star: 3});
render();
assert.match(read(), /场上 ★3 · 可选一项能力 \+1.*强化后预算不变.*5\/6.*当前场上羁绊/);
assert.doesNotMatch(read(), /★4|激活/);
me.ready = true;
render();
assert.ok(action('buy').disabled);
me.ready = false;
state.connectionLostAt = 1;
render();
assert.ok(action('buy').disabled);
state.connectionLostAt = 0;
render();
const oldButton = action('buy');
chess.round++;
render();
assert.ok(!find('chess-shop-preview'));
await click(oldButton);
await click(action('shop-preview'));
const oldOffer = action('buy');
me.shop[0] = {...me.shop[2], slot: 0};
render();
assert.ok(!find('chess-shop-preview'));
await click(oldOffer);
assert.deepEqual(requests, []);
media.matches = false;
render();
assert.ok(!action('shop-preview'));
click(action('buy'));
assert.deepEqual(requests, [{room_id: 'R', player_token: 'p', action: 'buy', slot: 0}]);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=Path(__file__).resolve().parents[1],
            capture_output=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
