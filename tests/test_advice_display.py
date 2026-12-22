"""Exercise the hand-controlled card, including the overlay's input lifecycle."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class AdviceDisplayTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            capture_output=True, text=True, encoding="utf-8", timeout=12,
            input="""
import assert from 'node:assert/strict';
import {state} from './static/core/state.js';
import {currentReading, renderHeroAdvice, syncAdviceEvent} from './static/tactical/hero-advice.js';
import {adviceHighlight} from './static/tactical/advice/highlights.js';
import {saveAdvicePreference} from './static/tactical/advice/preference.js';
const self = {id:'a', player_id:1, owner_seat_id:3, name:'火葬者', hero_code:'fire_funeral',
              position:{x:1,y:2}, statuses:[], stats:{attack_range:2}, attacks_used:0, attacks_per_turn:1};
const rival = {id:'b', player_id:2, owner_seat_id:4, name:'盲人剑士', hero_code:'excel_r120',
               position:{x:7,y:2}, mana:3, stats:{attack_range:1}, statuses:[]};
const line = [{x:1,y:2},{x:1,y:3}];
const actions = {attacks_left:1, actions:[
    {code:'attack',kind:'attack',name:'普攻',available:true,preview:{cells:[],target_unit_ids:[],
     attack_guide:{reach:2,origins:[self.position],rejected:{b:'目标超出普攻范围。'}}}},
    {code:'great_funeral',kind:'skill',name:'大火葬',available:true,preview:{requires_target:false,cells:line}}
]};
const b = {board:{width:10,height:10},units:[self,rival], active_turn_unit_id:'a', turn_number:1,
           input_player:1, active_units:[{unit_id:'a',actions}],logs:[]};
state.room = {mode:'bp',match_id:'r-1',viewer_player_id:3,viewer_team_id:1,active_seat_id:3,
              seats:[{player_id:3,team_id:1,controller_type:'human'}]};
Object.assign(state,{battle:b,screen:'battle',rightRailCollapsed:true,battleDockTab:'info'});
""" + checks)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_specific_advice_survives_short_range_warning_and_enemy_filter(self):
        self.run_js("""
const before = JSON.stringify(b);
const reading = currentReading(self,rival,b,actions);
assert.equal(reading.entries.length,3);
const first = reading.entries[reading.first];
assert.equal(first.speaker,self);
assert.match(first.text,/超出普攻射程.*还剩3魔/);
const threat = adviceHighlight(rival,true,first);
assert.equal(threat.cells.length,8);
assert.ok(threat.cells.every(p => Math.max(Math.abs(p.x-7),Math.abs(p.y-2)) === 1));
assert.equal(currentReading(self,{...rival,statuses:[{name:'隐身'}]},b,actions),null);
assert.equal(currentReading(self,{...rival,position:null},b,actions),null);
const own = currentReading(self,self,b,actions);
assert.deepEqual(adviceHighlight(self,false,own.entries[0]).cells,line);
assert.deepEqual(JSON.stringify(b),before);
""")

    def test_explosion_uses_one_anchor_and_clips_to_board_even_for_large_units(self):
        self.run_js("""
const beast = {...rival,hero_code:'excel_r351',position:{x:0,y:0},
               occupied_cells:[{x:0,y:0},{x:1,y:0},{x:0,y:1},{x:1,y:1}],traits:[{name:'热源死爆'}]};
const cells = adviceHighlight(beast,true,{slot:0}).cells;
assert.equal(cells.length,36);
assert.ok(cells.every(c => c.x <= 5 && c.y <= 5 && c.x >= 0 && c.y >= 0));
assert.equal(adviceHighlight(beast,false,{slot:2}).caption,'被破坏时波及');
assert.deepEqual(adviceHighlight(beast,true,{slot:1,cells:line,tone:'move'}).cells,line);
assert.equal(adviceHighlight({...beast,statuses:[{name:'隐身'}]},true,{slot:0}),null);
""")

    def test_card_paging_polling_hover_touch_and_manual_eligibility(self):
        self.run_js(MOCK_DOM + """
state.rightRailCollapsed = false;
renderHeroAdvice(rival);
const [voice, next] = card.children[0].children;
const lineNode = voice.children[2];
const first = lineNode.textContent;
voice.fire('pointerenter',{pointerType:'mouse'});
assert.equal(marked(),8);
const snapshot=JSON.stringify(b);
renderHeroAdvice(rival);
assert.equal(marked(),8);
voice.fire('pointerleave');
assert.equal(marked(),0);
next.onclick();
assert.notEqual(lineNode.textContent,first);
renderHeroAdvice(rival);
assert.notEqual(lineNode.textContent,first);
voice.fire('pointerdown',{isPrimary:true,pointerType:'touch'});
assert.equal(marked(),0);
hold();
assert.equal(marked(),8);
voice.fire('pointerup',{pointerType:'touch'});
assert.equal(marked(),0);
assert.equal(JSON.stringify(b),snapshot);
voice.fire('pointerenter',{pointerType:'mouse'});
state.selectedActionCode='attack';
const readingBeforeSelection = lineNode.textContent;
renderHeroAdvice(rival);
assert.equal(marked(),0);
assert.equal(card.hidden,false);
assert.equal(lineNode.textContent,readingBeforeSelection);
next.onclick();
assert.notEqual(lineNode.textContent,readingBeforeSelection);
assert.equal(state.selectedActionCode,'attack');
state.selectedActionCode='';
state.room.viewer_ai_takeover=true;
renderHeroAdvice(rival);
assert.equal(card.hidden,true);
""")

    def test_random_turn_shortcut_uses_only_visible_rivals_and_preserves_actor(self):
        self.run_js(MOCK_DOM + """
state.room.mode='random';
const hidden = {...rival,id:'c',position:{x:2,y:2},statuses:[{name:'隐身'}]};
const nearer = {...rival,id:'d',position:{x:3,y:2}};
const gone = {...rival,id:'e',position:{x:2,y:2},occupied_cells:[]};
b.units.push(gone,hidden,nearer);
let inspected;
const open=id=>{inspected=id;};
renderHeroAdvice(self, open);
const [voice, next, track, back, matchup] = card.children[0].children;
assert.equal(next.hidden,true);
assert.equal(back.hidden,true);
assert.equal(matchup.hidden,false);
assert.match(matchup.textContent,/看对阵/);
window.fire('resize');
assert.equal(card.hidden,false);
assert.equal(matchup.hidden,false);
matchup.onclick();
assert.equal(inspected,nearer.id);
assert.equal(b.active_turn_unit_id,self.id);
inspected=null;
nearer.statuses=[{name:'隐身'}];
matchup.onclick();
assert.equal(inspected,null);
state.rightRailCollapsed=false;
renderHeroAdvice(rival,open);
assert.match(voice.children[0].textContent,/火葬者说/);
assert.match(voice.children[1].textContent,/对阵 盲人剑士/);
assert.equal(matchup.hidden,true);
assert.equal(back.hidden,false);
const first=voice.children[2].textContent;
back.onclick();
assert.match(next.textContent,/3\\/3/);
next.onclick();
assert.equal(voice.children[2].textContent,first);
state.rightRailCollapsed=true;
rival.statuses=[{name:'隐身'}];
b.turn_number++;
renderHeroAdvice(self,open);
assert.equal(matchup.hidden,true);
saveAdvicePreference('inspect');
b.turn_number++;
renderHeroAdvice(self,open);
assert.equal(card.hidden,true);
""")

    def test_selected_skill_tracks_visible_opponent_without_touching_the_choice(self):
        self.run_js(MOCK_DOM + """
const {syncAdviceHover} = await import('./static/tactical/hero-advice.js');
const near = {...rival,id:'near',name:'艾莉',hero_code:'ellie',position:{x:3,y:2}};
const hidden = {...rival,id:'secret',name:'不可见',position:{x:2,y:2},statuses:['隐身']};
b.units.push(near, hidden);
const payload = {optionCode:'swap',targetUnitId:''};
Object.assign(state,{selectedActionCode:'wavelength_conversion',stagedPayload:payload});
renderHeroAdvice(self);
const [voice,next] = card.children[0].children;
const subject = () => voice.children[1].textContent;
assert.match(subject(),/艾莉/);
state.hoveredUnitId = rival.id;
syncAdviceHover();
assert.match(subject(),/盲人剑士/);
assert.equal(voice.children[0].textContent,'火葬者说');
assert.doesNotMatch(voice.children[2].textContent,/超出普攻射程/);
next.onclick();
const second = voice.children[2].textContent;
syncAdviceHover();
renderHeroAdvice(self);
assert.equal(voice.children[2].textContent,second);
assert.equal(state.stagedPayload,payload);
state.hoveredUnitId = hidden.id;
syncAdviceHover();
assert.match(subject(),/艾莉/);
state.hoveredUnitId = '';
payload.targetUnitId = rival.id;
renderHeroAdvice(self);
assert.match(subject(),/盲人剑士/);
assert.equal(state.selectedActionCode,'wavelength_conversion');
rival.banished=true;
near.position=null;
renderHeroAdvice(self);
assert.equal(card.hidden,false);
assert.equal(subject(),'');
assert.equal(voice.children[0].textContent,'火葬者说');
""")

    def test_chain_source_beats_nearest_and_uses_own_responder_even_without_turn(self):
        self.run_js(MOCK_DOM + """
const ally = {...self, id:'ally',name:'队友',owner_seat_id:5};
const responder = {...self,id:'s',name:'应答者',position:{x:4,y:2}};
const near = {...rival,id:'near',name:'艾莉',hero_code:'ellie',position:{x:3,y:2}};
b.units.unshift(ally, near, responder);
state.room.active_seat_id=4;
b.input_player=2;
b.active_turn_unit_id=rival.id;
b.pending_chain={current_unit_id:responder.id,queued_action:{actor_id:rival.id}};
state.selectedActionCode='light_wall';
state.stagedPayload={targetUnitIds:[responder.id]};
const before=JSON.stringify(state.stagedPayload);
renderHeroAdvice(null);
const [voice,next]=card.children[0].children;
assert.equal(card.hidden,false);
assert.match(voice.children[0].textContent,/应答者说/);
assert.match(voice.children[1].textContent,/对阵 盲人剑士/);
next.onclick();
assert.equal(JSON.stringify(state.stagedPayload),before);
assert.equal(state.selectedActionCode,'light_wall');
state.rightRailCollapsed=false;
state.battleDockTab='info';
renderHeroAdvice(near);
assert.match(voice.children[1].textContent,/对阵 艾莉/);
state.rightRailCollapsed=true;
rival.statuses=[{name:'隐身'}];
renderHeroAdvice(null);
assert.match(voice.children[1].textContent,/对阵 艾莉/);
b.winner=2;
renderHeroAdvice(null);
assert.equal(card.hidden,true);
""")

    def test_avoid_action_labels_at_the_four_corners(self):
        self.run_js(MOCK_DOM + """
const corner=(left,top)=>({getBoundingClientRect:()=>({left,top,width:66,height:38,right:left+66,bottom:top+38})});
stage.querySelectorAll=selector=>{
    if (!selector.includes('.battle-action-cue')) return [];
    assert.match(selector,/unit-mark-group/);
    assert.match(selector,/battle-loss/);
    return [corner(5,5),corner(425,5),corner(425,453),corner(5,453)];
};
renderHeroAdvice(self);
assert.equal(card.hidden,false);
assert.equal(card.style.left,'12px');
assert.ok(parseInt(card.style.top)>=43);
""")

    def test_aim_forecast_and_pickable_board_leave_a_visible_read_only_fallback(self):
        self.run_js(MOCK_DOM + """
state.selectedActionCode='attack';
const box=(left,top,right,bottom)=>({getBoundingClientRect:()=>({
  left,top,right,bottom,width:right-left,height:bottom-top})});
let packed=false;
stage.querySelectorAll=selector=>{
  if (selector.includes('#attack-preview')) {
    assert.match(selector,/#hover-card/);
    assert.match(selector,/#selection-tools/);
    return [box(0,0,250,260)];
  }
  if (selector.includes('.is-move-stop') && packed) return [box(0,0,500,500)];
  return [];
};
renderHeroAdvice(self);
assert.equal(card.hidden,false);
assert.ok(parseInt(card.style.left)>=250);
packed=true;
renderHeroAdvice(self);
assert.equal(card.hidden,false);
assert.equal(card.classList.contains('is-passive'),true);
assert.ok(parseInt(card.style.left)>=250 || parseInt(card.style.top)>=260);
state.selectedActionCode='';
renderHeroAdvice(self);
assert.equal(card.classList.contains('is-passive'),false);
assert.equal(card.hidden,false);
""")

    def test_recent_tips_are_bounded_read_only_and_scoped_to_a_match(self):
        self.run_js(MOCK_DOM + """
const {rememberAdvice,syncAdviceRecap}=await import('./static/tactical/advice/recap.js');
let panel;
const recent={before(node){panel=node;}};
document.getElementById=id=>id==='recent-actions'?recent:null;
document.createTextNode=textContent=>({textContent});
El.prototype.prepend=function(item){
  this.children=this.children.filter(c=>c!==item);
  this.children.unshift(item);
  item.parentElement=this;
};
Object.defineProperty(El.prototype,'lastElementChild',{get(){return this.children.at(-1);}});
El.prototype.remove=function(){
  if(this===panel)panel=null;
  if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(c=>c!==this);
};
syncAdviceRecap('game-1');
for(let i=1;i<=15;i++)rememberAdvice('turn',2,'火葬者说','提示'+i);
const list=panel.children[1];
assert.equal(list.children.length,12);
rememberAdvice('turn',2,'火葬者说','提示5');
assert.equal(list.children[0].children[1].textContent,'提示5');
assert.equal(list.children.filter(li=>li.children[1].textContent==='提示5').length,1);
syncAdviceRecap('game-2');
assert.equal(panel,null);
syncAdviceRecap(null);
rememberAdvice('turn',3,'火葬者说','不显示');
assert.equal(panel,null);
""")

    def test_typing_keeps_its_place_and_only_counts_down_after_reading(self):
        self.run_js(MOCK_DOM + """
Object.defineProperty(El.prototype,'textContent',{
  get(){return this.children.length ? this.children.map(c=>c.textContent).join('') : this.text || '';},
  set(value){this.text=value;}
});
El.prototype.replaceChildren=function(fragment){this.children=[]; this.append(...fragment.children);};
document.createDocumentFragment=()=>new El();
document.createTextNode=textContent=>({textContent});
document.createElement=tag=>Object.assign(new El(),{tag});
const pending=new Map();
let fid=0, timeout;
globalThis.requestAnimationFrame=fn=>{pending.set(++fid,fn);return fid;};
globalThis.cancelAnimationFrame=id=>pending.delete(id);
globalThis.setTimeout=(fn,delay)=>timeout={fn,delay};
globalThis.clearTimeout=id=>{if(timeout===id)timeout=null;};
const tick=ms=>{
  const todo=[...pending.values()];
  pending.clear();
  for(const fn of todo) fn(performance.now()+ms);
};
state.rightRailCollapsed=false;
renderHeroAdvice(rival);
tick(130);
const row=card.children[0], [voice,next]=row.children, lineNode=voice.children[2];
const letters=()=>lineNode.children.flatMap(el=>el.tag==='strong'?el.children:[el]);
const hidden=()=>letters().filter(c=>c.style.opacity==='0').length;
assert.ok(hidden()>0 && hidden()<letters().length);
assert.ok(!timeout);
assert.deepEqual(lineNode.children.filter(c=>c.tag==='strong').map(c=>c.textContent),['2格','3魔']);
const first=letters()[0];
state.battle={...b};
renderHeroAdvice(rival);
assert.equal(first,letters()[0]);
row.fire('pointerenter');
voice.fire('click');
assert.equal(hidden(),0);
assert.ok(!timeout);
row.fire('pointerleave');
assert.ok(timeout);
next.onclick();
tick(100);
assert.ok(!timeout && hidden()>0);
voice.fire('keydown',{key:'Enter',preventDefault(){}});
assert.ok(!hidden() && timeout);
next.onclick();
tick(10000);
assert.ok(!hidden() && timeout);
next.onclick();
tick(100);
assert.ok(hidden()>0);
state.selectedActionCode='attack';
renderHeroAdvice(rival);
assert.ok(hidden()>0);
assert.ok(!timeout);
tick(10000);
assert.equal(hidden(),0);
assert.ok(timeout);
assert.equal(card.hidden,false);
""")

    def test_inspector_cycles_from_recommended_tip_and_preserves_reading_time(self):
        self.run_js(MOCK_DOM + r"""
let clock = 1, timeout;
Date.now = () => clock;
globalThis.setTimeout = (fn,delay) => timeout = {fn,delay};
globalThis.clearTimeout = id => { if (id === timeout) timeout = null; };
state.rightRailCollapsed = false;
saveAdvicePreference('inspect');
Object.assign(self, {hero_code:'excel_r284',name:'毒蛇。巨蟒'});
b.round_number = 2;
renderHeroAdvice(self);
const row = card.children[0];
const [voice,next,track] = row.children;
const opening = timeout;
assert.match(next.textContent,/2\/3/);
assert.equal(timeout.delay,6500);
assert.equal(track.animation,'playing');
clock += 2000;
state.battle = {...b};
renderHeroAdvice(self);
assert.equal(timeout,opening);
row.fire('pointerenter');
assert.equal(timeout,null);
assert.equal(track.animation,'paused');
document.hidden = true;
document.fire('visibilitychange');
row.fire('pointerleave');
assert.equal(timeout,null);
clock += 10000;
document.hidden = false;
document.fire('visibilitychange');
assert.equal(timeout.delay,4500);
assert.equal(track.animation,'playing');
timeout.fn();
assert.match(next.textContent,/3\/3/);
timeout.fn();
assert.match(next.textContent,/1\/3/);
row.fire('pointerenter');
next.onclick();
assert.match(next.textContent,/2\/3/);
assert.equal(timeout,null);
row.fire('pointerleave');
assert.equal(timeout.delay,6500);
voice.fire('pointerenter',{pointerType:'mouse'});
assert.equal(timeout,null);
assert.ok(marked());
voice.fire('pointerleave');
assert.equal(marked(),0);
assert.ok(timeout);
row.focusVisible = true;
row.fire('focusin');
assert.equal(timeout,null);
row.focusVisible = false;
row.fire('focusout');
assert.ok(timeout);
globalThis.WujiangBattleFeedback = {reducedMotion:()=>true};
renderHeroAdvice(rival);
assert.match(next.textContent,/1\/3/);
assert.ok(timeout.delay > 6500);
assert.equal(track.animation,'cancelled');
state.selectedActionCode = 'attack';
renderHeroAdvice(rival);
assert.ok(timeout);
assert.equal(card.hidden,false);
state.rightRailCollapsed=true;
renderHeroAdvice(self);
assert.equal(timeout,null);
assert.equal(card.hidden,true);
""")

    def test_opening_stays_up_and_matchup_pauses_during_peek_and_wheel_reading(self):
        self.run_js(MOCK_DOM + """
const {syncAdviceTimer} = await import('./static/tactical/hero-advice.js');
const hover = new El();
const lookup = document.getElementById;
document.getElementById = id => id === 'hover-card' ? hover : lookup(id);
let clock = 1;
Date.now = () => clock;
let timeout;
globalThis.setTimeout = (fn, delay) => timeout = {fn, delay};
globalThis.clearTimeout = id => { if (timeout === id) timeout = null; };
renderHeroAdvice(self);
assert.equal(card.hidden,false);
assert.ok(!timeout);
clock += 20000;
renderHeroAdvice(self);
assert.equal(card.hidden,false);
state.rightRailCollapsed=false;
renderHeroAdvice(rival);
const delay=timeout.delay;
clock += 1500;
hover.classList.toggle('tactical-peek',true);
syncAdviceTimer();
assert.equal(timeout,null);
clock += 8000;
stage.fire('wheel');
renderHeroAdvice(rival);
assert.equal(card.hidden,false);
assert.equal(timeout,null);
const voice = card.children[0].children[0];
voice.fire('pointerenter',{pointerType:'mouse'});
hover.classList.toggle('tactical-peek',false);
syncAdviceTimer();
assert.equal(timeout,null);
voice.fire('pointerleave');
assert.equal(timeout.delay,delay-1500);
timeout.fn();
assert.equal(card.hidden,false);
assert.match(card.children[0].children[1].textContent,/2[/]3/);
""")

    def test_chain_receipt_waits_for_resolution_and_respects_inspect_only(self):
        self.run_js(MOCK_DOM + """
const chain = {...b, active_turn_unit_id:rival.id, pending_chain:{current_unit_id:self.id,queued_action:{actor_id:rival.id}},
               logs:['盲人剑士 的普攻被回避，本回合攻击次数重置。'],
               units:[self,{...rival,attacks_used:0}]};
state.battle = chain;
let clock = 1;
Date.now = () => clock;
syncAdviceEvent(b);
renderHeroAdvice(self);
assert.equal(card.hidden,false);
const voice = card.children[0].children[0];
assert.match(voice.children[1].textContent,/对阵 盲人剑士/);
assert.doesNotMatch(voice.children[2].textContent,/重置|超出普攻射程/);
clock += 30000;
syncAdviceEvent(chain);
renderHeroAdvice(self);
assert.equal(card.hidden,false);
assert.equal(voice.children[0].textContent,'火葬者说');
state.battle = {...chain,pending_chain:null};
syncAdviceEvent(chain);
renderHeroAdvice(self);
assert.equal(voice.children[0].textContent,'火葬者说');
assert.match(voice.children[2].textContent,/盲人剑士.*重置/);
hideCard();
syncAdviceEvent(state.battle);
renderHeroAdvice(self);
assert.equal(card.hidden,false);
assert.doesNotMatch(voice.children[2].textContent,/重置/);
assert.match(voice.children[1].textContent,/对阵 盲人剑士/);
saveAdvicePreference('inspect');
syncAdviceEvent(b);
renderHeroAdvice(self);
assert.equal(card.hidden,true);
state.rightRailCollapsed=false;
renderHeroAdvice(rival);
assert.equal(card.hidden,false);
saveAdvicePreference('off');
renderHeroAdvice(rival);
assert.equal(card.hidden,true);
""")


MOCK_DOM = """
const rect = {left:0,top:0,width:500,height:500,right:500,bottom:500};
class El {
  constructor() {
    this.children=[]; this.dataset={}; this.style={}; this.events={}; this.hidden=true;
    const classes = new Set();
    this.classList={contains:c=>classes.has(c), toggle:(c,set)=>set?classes.add(c):classes.delete(c)};
  }
  addEventListener(k,handler) { this.events[k]=handler; }
  matches(selector) { return selector === ':has(:focus-visible)' && this.focusVisible; }
  animate() { return {play:()=>this.animation='playing',pause:()=>this.animation='paused',
                       cancel:()=>this.animation='cancelled'}; }
  fire(k,info={}) { this.events[k](info); }
  append(...children) { this.children.push(...children); for(const c of children)c.parentElement=this; }
  remove() { if (this.parentElement) this.parentElement.children=[]; this.parentElement=null; }
  get isConnected() { return !!this.parentElement; }
  setAttribute() {}
  toggleAttribute() {}
  removeAttribute(k) { if (k==='data-advice-mark') delete this.dataset.adviceMark; }
  closest() { return this; }
  getBoundingClientRect() { return this===stage || this===board ? rect : {left:0,top:0,right:20,bottom:20,width:20,height:20}; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
}
const stage=new El(),board=new El(),card=new El();
stage.append(card);
board.append(...Array.from({length:100},()=>new El()));
const marked=()=>board.children.filter(c=>c.dataset.adviceMark).length;
globalThis.window = new El();
globalThis.document = Object.assign(new El(), {
  hidden:false, getElementById:id=>({'turn-advice':card,'board-stage':stage,board})[id],
  createElement:()=>new El()});
globalThis.requestAnimationFrame=fn=>fn();
globalThis.cancelAnimationFrame=()=>{};
let hold,hideCard;
globalThis.setTimeout=(fn,delay)=>{if(delay===350)hold=fn;else hideCard=fn;};
globalThis.clearTimeout=()=>{};
"""
