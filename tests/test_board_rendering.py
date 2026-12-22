"""Exercise the battlefield renderer with fresh snapshots without a game server."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class BoardRenderingTests(unittest.TestCase):
    def run_js(self, script):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=Path(__file__).resolve().parents[1],
            timeout=10, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dense_summons_keep_hit_targets_but_update_changed_pieces_and_fields(self):
        self.run_js("""
import assert from 'node:assert/strict';
import {state} from './static/core/state.js';
import {renderBoard} from './static/tactical/battle-ui.js';

class Node {
  children = [];
  dataset = {};
  style = {setProperty(k, v) { this[k] = v; }};
  className = '';
  classList = {
    contains: k => this.className.split(' ').includes(k),
    add: k => this.className = [...new Set([...this.className.split(' '), k])].join(' '),
    remove: k => this.className = this.className.split(' ').filter(s => s !== k).join(' '),
    toggle: (k, yes) => yes ? this.classList.add(k) : this.classList.remove(k),
  };
  setAttribute(k, v) { this[k] = v; }
  getAttribute(k) { return this[k]; }
  addEventListener() {}
  get childElementCount() { return this.children.length; }
  get firstElementChild() { return this.children[0]; }
  get lastElementChild() { return this.children.at(-1); }
  set innerHTML(v) { this.markup = v; this.replaceChildren(); }
  replaceChildren() { this.children = []; }
  append(node) { this.children.push(node); node.parentElement = this; }
  remove() { const a = this.parentElement.children; a.splice(a.indexOf(this), 1); }
}
const board = new Node(), overlays = new Node();
globalThis.document = {
  getElementById: id => ({board, 'board-pieces':overlays})[id],
  createElement: () => new Node(),
};
state.room = {room_id:'mock', seat_count:4, viewer_player_id:1, team_ids:[1,2,3,4]};
const troop = n => ({id:'t'+n, player_id:n%4+1, name:'报信乌鸦'+n, is_summon:true,
  hp:1, max_hp:1, mana:0, max_mana:0, statuses:[], position:{x:n%16, y:Math.floor(n/16)}});
state.battle = {
  board:{width:16,height:11, terrain:[{x:1,y:10,kind:'wall'}]},
  units:Array.from({length:112}, (_,n) => troop(n)),
  field_effects:[{name:'报信乌鸦威压', description:'速+1',cells:[{x:0,y:0},{x:1,y:0}]}],
};
state.aiPreview = {type:'move', visibleCount:1, cells:[{x:1,y:0}], name:'移动'};
renderBoard();
const cells = board.children.slice(), [a,b,c] = cells;
assert.equal(cells.length, 176);
const piece = a.lastElementChild, tag = a.firstElementChild, changed = b.lastElementChild;
assert.equal(tag.firstElementChild.textContent, '威压');
assert.ok(!a.classList.contains('is-repeated-field'));
assert.ok(b.classList.contains('is-repeated-field'));
assert.match(b.getAttribute('aria-label'), /报信乌鸦威压/);
assert.equal(b.dataset.aiPreview, 'move');
assert.ok(cells[161].classList.contains('is-terrain-wall'));
state.aiPreview = null;
state.battle = structuredClone(state.battle);
state.battle.units[1].hp = .5;
state.battle.units[1].name = '受伤';
state.battle.board.terrain = [];
renderBoard();
assert.ok(cells.every((cell,i) => cell === board.children[i]));
assert.equal(a.lastElementChild, piece);
assert.equal(a.firstElementChild, tag);
assert.notEqual(b.lastElementChild, changed);
assert.equal(b.lastElementChild.style['--hp-angle'], '180deg');
assert.match(b.getAttribute('aria-label'), /受伤/);
assert.equal(b.dataset.aiPreview, undefined);
assert.ok(!b.classList.contains('is-ai-current'));
assert.ok(!cells[161].classList.contains('is-terrain-wall'));
state.battle.units[0].position = {x:1,y:10};
state.battle.units[1].banished = true;
state.battle.field_effects[0].description = '新说明';
renderBoard();
assert.ok(!a.classList.contains('has-unit'));
assert.equal(cells[161].firstElementChild.dataset.unitId, 't0');
assert.match(a.getAttribute('aria-label'), /新说明/);
const refreshed = a.firstElementChild;
state.battle.field_effects[0].duration = 2;
state.battle.field_effects.push({name:'大火葬余烬', board_marker:'火', cells:[{x:0,y:0}]});
renderBoard();
assert.notEqual(a.firstElementChild, refreshed);
assert.equal(a.firstElementChild.firstElementChild.textContent, '威压+1');
assert.equal(a.firstElementChild.childElementCount, 1);
assert.match(a.getAttribute('aria-label'), /大火葬余烬/);
const combined = a.firstElementChild;
state.battle.field_effects[0].duration = 1;
renderBoard();
assert.equal(a.firstElementChild, combined); // The shared pressure marker has no individual counter.
assert.ok(b.classList.contains('has-ghost'));
state.battle.field_effects = [];
state.battle.units[1].banished = false;
state.battle.units.push({...troop(175),position:{x:2,y:0},statuses:[{name:'附身',carrier_id:'t2'}]});
renderBoard();
assert.equal(a.childElementCount, 0);
assert.equal(b.childElementCount, 1);
assert.ok(!b.classList.contains('is-repeated-field'));
assert.equal(b.firstElementChild.dataset.unitId, 't1');
assert.equal(c.firstElementChild.dataset.unitId, 't2');
assert.match(c.getAttribute('aria-label'), /附身者/);
assert.equal(overlays.firstElementChild.dataset.carrierId, 't2');
const area = cells.map((_,i) => ({x:i%16, y:Math.floor(i/16)}));
const field = {name:'全场测试', board_marker:'圣', cells:area};
state.battle.field_effects = [field];
renderBoard();
assert.ok(board.classList.contains('has-uniform-field'));
assert.match(b.getAttribute('aria-label'), /全场测试/);
state.battle.field_effects = [{...field,cells:area.slice(1)},{...field,cells:[area[0]]}];
renderBoard();
assert.ok(!board.classList.contains('has-uniform-field'));
state.room.room_id = 'new';
renderBoard();
assert.notEqual(board.firstElementChild, a);
""")

    def test_field_hover_pin_dismiss_and_handoff_to_targeting(self):
        self.run_js("""
import assert from 'node:assert/strict';
import {state} from './static/core/state.js';
import {syncFieldInspector} from './static/tactical/field-inspector.js';
const rect = (left,top,width,height) => ({left,top,width,height,right:left+width,bottom:top+height});
class Node extends EventTarget {
  classList = {add(){},remove(){},toggle(){}};
  children = [];
  offsetWidth = 292; offsetHeight = 145;
  append(...nodes){this.children.push(...nodes); for(const n of nodes) n.parent = this;}
  remove(){if(this.parent) this.parent.children=this.parent.children.filter(c=>c!==this);}
  replaceChildren(){this.children=[];}
  setAttribute(){}
  matches(){return false;}
  querySelectorAll(){return [];}
  getBoundingClientRect(){return this.bounds;}
  style={};
}
globalThis.document = new Node();
document.createElement=()=>new Node();
globalThis.window = new Node();
const board = new Node(), stage = new Node(), cell = new Node();
stage.bounds = rect(12,110,310,470);
board.bounds = rect(22,120,290,290);
cell.bounds = rect(285,120,27,27);
cell.dataset = {x:9,y:0};
const marker={closest:()=>cell,contains:target=>target===board};
board.contains=t=>t===marker;
board.closest=()=>marker;
stage.querySelector=()=>board;
state.screen='battle';
state.room={viewer_player_id:1};
state.selectedUnitId='u';
state.battle={input_player:1,units:[{id:'u',player_id:1}],active_units:[{unit_id:'u',
   actions:{actions:[{kind:'move',code:'move',available:true}]}}],field_effects:[
  {name:'大火葬余烬',board_marker:'火',description:'灼烧穿行单位',cells:[{x:9,y:0}]},
  {name:'报信乌鸦威压',description:'同名效果不叠加',cells:[{x:9,y:0}]},
]};
const sync=()=>syncFieldInspector(stage,state.battle);
const send=type=>board.dispatchEvent(new Event(type));
sync();
send('pointerover');
const card=stage.children[0];
const text=card.children.map(n=>n.textContent).join('');
assert.match(text,/大火葬余烬.*灼烧穿行单位.*报信乌鸦威压.*同名效果不叠加/);
assert.ok(parseFloat(card.style.left)>=0 && parseFloat(card.style.left)+292<=310);
const leave=()=>board.dispatchEvent(Object.assign(new Event('pointerout'),{relatedTarget:null}));
leave();assert.equal(stage.children.length,0);
send('click');leave();sync();
assert.equal(stage.children[0],card);
document.dispatchEvent(Object.assign(new Event('keydown'),{key:'Escape'}));
assert.equal(stage.children.length,0);
send('click');
state.selectedActionCode='move';sync();
assert.equal(stage.children.length,0);
send('click');assert.equal(stage.children.length,0);
state.selectedActionCode=null;sync();send('click');
assert.equal(stage.children.length,1);
state.battle.field_effects=[];sync();
assert.equal(stage.children.length,0);
""")

    def test_consecutive_cues_clear_status_labels_and_prioritize_the_latest(self):
        self.run_js("""
import assert from 'node:assert/strict';
import {showCombatAction,clearCombatCues} from './static/tactical/combat-cues.js';
const rect=(left,top,width,height)=>({left,top,width,height,right:left+width,bottom:top+height});
const actorRect=rect(170,170,60,60);
const tagRect=rect(168,153,62,22);
const bubbleRect=rect(126,237,170,64);
const frame=rect(0,0,400,400);
const actor={dataset:{unitId:'u'},getBoundingClientRect:()=>actorRect};
const stage={getBoundingClientRect:()=>frame,querySelector:()=>null,
  querySelectorAll:s=>s.includes('data-unit-id')?[actor]:[tagRect,bubbleRect].map(r=>({getBoundingClientRect:()=>r}))};
const labels=[];
const layer={getBoundingClientRect:()=>frame,append:(_,node)=>labels.push(node)};
globalThis.window=globalThis;
globalThis.document={getElementById:id=>({'battle-readouts':layer,'board-stage':stage})[id],
  createElement:()=>({style:{setProperty(){}},dataset:{},offsetWidth:96,offsetHeight:36,remove(){},append(){},
    classList:{toggle(k,v){this[k]=v}}})};
for (const name of ['报信乌鸦','鸦群']) {
  showCombatAction('battle-readouts',{kind:'skill',actor_id:'u',display_name:name},
    {units:[{id:'u',name:'超级信鸦'}]},1200);
}
assert.equal(labels[0].classList['is-prior'],true);
assert.equal(labels[1].classList['is-prior'],false);
const avoid=[actorRect,tagRect,bubbleRect];
for(const node of labels) {
  assert.equal(node.style.visibility,'visible');
  const box=rect(parseFloat(node.style.left),parseFloat(node.style.top),96,36);
  for(const r of avoid) assert.ok(box.bottom<=r.top||box.top>=r.bottom||box.left>=r.right||box.right<=r.left);
  avoid.push(box);
}
clearCombatCues('battle-readouts');
""")

    def test_open_dock_limits_wheel_even_when_all_squares_are_occupied(self):
        self.run_js("""
import assert from 'node:assert/strict';
import {wheelViewport as viewport} from './static/tactical/battle-ui.js';
import {actionWheelPosition} from './static/tactical/action-readability.js';
const rect = (x,y,width,height) => ({left:x,top:y,width,height,right:x+width,bottom:y+height});
const stage = rect(6,97,378,698);
const dock = rect(6,456,378,387);
const view = viewport(stage,dock);
assert.deepEqual(view,{width:378,height:359});
const crowd = [rect(0,0,378,359)];
const wheel = actionWheelPosition(view,rect(30,258,46,46),null,crowd,318,165,8);
assert.ok(stage.top + wheel.top + 165 < dock.top);
assert.deepEqual(viewport(stage,null),{width:378,height:698});
assert.deepEqual(viewport(stage,null,rect(20,740,52,44)),{width:378,height:643});
assert.deepEqual(viewport(stage,dock,rect(20,740,52,44)),view);
assert.deepEqual(viewport(rect(11,110,686,693),rect(376,110,379,693)),{width:365,height:693});
assert.deepEqual(viewport(rect(17,106,988,779),rect(1006,106,417,779)),{width:988,height:779});
""")
