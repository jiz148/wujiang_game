"""自走棋拖放只负责手势和命中，选将、可落点和请求继续由点击路径决定。"""
import shutil
import subprocess
import unittest
from pathlib import Path


class AutoChessDeploymentDragTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node for frontend events")
    def test_drag_reuses_current_legal_button_and_survives_panel_refresh(self):
        script = r"""
import assert from 'node:assert/strict';
import { state } from './static/core/state.js';
import { bindDeploymentDrag } from './static/tactical/deployment-drag.js';

const piece = { id: 'p', x: 0, y: 1 };
state.screen = 'autochess';
state.room = { room_id: 'ABC123', autochess: {
  round: 2, phase: 'preparation', viewer_id: 1, players: [{seat_id: 1, fielded: [piece]}],
}};
globalThis.window = new EventTarget();
let refresh, selections = 0, submissions = 0, picked = false;
globalThis.MutationObserver = class {
  constructor(fn) { refresh = fn; }
  observe() {}
  disconnect() {}
};
const classList = {add(){}, remove(){}, toggle(){}, contains: () => picked};
const source = {dataset:{pieceId:'p'}, isConnected:true, style:{removeProperty(){}}, classList,
  click() { picked = true; selections++; }};
function cell(x, y, legal = true) {
  return {dataset:{x, y, pieceId:'p'}, classList, offsetWidth:46, offsetLeft:x*48, offsetTop:y*48,
    matches:()=>legal, getBoundingClientRect:()=>({width:23}), closest(){return this},
    click(){ submissions++; assert.deepEqual([x,y],[1,2]); }};
}
const origin = cell(0,1), grip = cell(1,1), hovered = cell(2,2);
let destination = cell(1,2);
globalThis.document = {elementsFromPoint:()=>[grip], elementFromPoint:()=>hovered};
const panel = Object.assign(new EventTarget(), {
  classList, getAttribute:()=>null,
  setPointerCapture(){}, hasPointerCapture:()=>false,
  querySelector(selector) {
    if (selector.endsWith('.is-picked')) return picked ? source : null;
    return [origin,destination].find(({dataset:{x,y}}) =>
      selector.includes(`[data-x="${x}"][data-y="${y}"]`));
  },
});
bindDeploymentDrag(panel);
panel.closest = () => source;
function send(type, x = 0) {
  const target = type === 'pointerdown' ? panel : window;
  target.dispatchEvent(Object.assign(new Event(type), {
    clientX:x, clientY:0, button:0, isPrimary:true, pointerId:7, pointerType:'touch', key:'Escape',
  }));
}
send('pointerdown'); send('pointermove', 3); send('pointerup', 3);
assert.equal(selections, 0);  // 手指轻微抖动，等真正的 click 处理。
for (const stop of ['pointercancel','keydown','blur']) {
  send('pointerdown'); send('pointermove', 25); send(stop); send('pointerup', 25);
}
assert.equal(selections, 1);
assert.equal(submissions, 0);
send('pointerdown'); send('pointermove', 25);
destination = cell(1,2,false);
refresh(); send('pointerup',25);
assert.equal(submissions, 0);  // 轮询使旧落点失效。
destination = cell(1,2);
send('pointerdown'); send('pointermove',25);
destination.click = () => assert.fail('clicked stale cell');
destination = cell(1,2);
refresh(); send('pointerup',25); send('pointerup',25);
assert.equal(submissions, 1);  // 多格棋子从第二格拿起，放下仍以第一格为锚点。
send('pointerdown'); send('pointermove',25);
state.room.autochess.round++;
refresh(); send('pointerup',25);
assert.equal(submissions, 1);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=Path(__file__).resolve().parents[1],
            timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
