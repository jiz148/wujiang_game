"""Readable turn labels are derived from visible seats, not the current input prompt."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class TurnBarTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "--input-type=module", "-"],
            input="""
import assert from "node:assert/strict";
import { state } from "./static/core/state.js";
import { inspectBoardUnit, inspectedUnit } from "./static/core/net.js";
import { bindTurnBar, renderTurnBar, visibleTurns } from "./static/tactical/turn-bar.js";
const a = {id:"a", name:"岩石兵", player_id:2, owner_seat_id:2};
const b = {id:"b", name:"吉娜", player_id:1, owner_seat_id:3};
const c = {id:"c", name:"巨盾剑士", player_id:1, owner_seat_id:1};
state.screen = "battle";
state.room = {active_seat_id:3, viewer_player_id:3, seats:[
  {player_id:1, team_id:1, name:"山海", is_ai:true},
  {player_id:2, team_id:2, name:"听风", ai_takeover:true},
  {player_id:3, team_id:1, name:"林间有鹿"},
]};
state.battle = {units:[a,b,c], active_turn_unit_id:a.id, active_player:2, input_player:1,
  turn_number:4, pending_chain:{current_unit_id:b.id},
  turn_preview:[a,b,c].map(u=>({kind:"hero", unit_id:u.id, seat_id:u.owner_seat_id, team_id:u.player_id}))};
""" + checks,
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_actor_owner_extra_turns_and_masked_entries(self):
        state = """
state.battle.turn_preview.push({...state.battle.turn_preview[2], extra:true},
  {kind:"army",team_id:1}, {kind:"unknown",unit_id:"a"},
  {kind:"hero",unit_id:"missing",seat_id:2,team_id:2});
const turns = visibleTurns();
assert.deepEqual(turns.map(t=>t.unitId), ["a","b","c","c",null,null,null]);
assert.deepEqual(turns.slice(0,3).map(t=>[t.player,t.mine,t.control]),
  [["听风",false,"托管"],["林间有鹿",true,""],["山海",false,"AI"]]);
assert.equal(turns[3].extra,true);
assert.equal(turns[4].name,"军队");
for (const t of turns.slice(5)) {
  assert.equal(t.kind,"unknown"); assert.equal(t.player,""); assert.equal(t.seatId,null); assert.equal(t.teamId,null);
}
state.room.viewer_player_id = null;
assert(!visibleTurns().some(t=>t.mine));
state.battle.winner=1;
assert.deepEqual(visibleTurns(),[]);
"""
        self.run_js(state)

    def test_legacy_replay_only_links_unambiguous_public_units(self):
        self.run_js("""
delete state.battle.turn_preview;
state.battle.control_handoff_unit_id = c.id;
state.battle.next_turn_unit_id = "absent";
state.battle.next_turn_unit_name = "隐身者";
assert.deepEqual(visibleTurns().map(t=>t.name), ["巨盾剑士"]);
state.battle.units.push({...c,id:"clone"});
assert.equal(visibleTurns()[0].unitId,null);
assert.equal(visibleTurns()[0].name,"未公开");
""")

    def test_reading_does_not_overwrite_response_or_pinned_unit(self):
        self.run_js("""
state.selectedUnitId=b.id;
state.selectedActionCode="light_wall";
state.stagedPayload={chainTarget:c.id};
inspectBoardUnit(a);
inspectBoardUnit(c,{openInfo:false});
assert.equal(inspectedUnit(),a);
assert.equal(state.rightRailCollapsed,false);
assert.equal(state.battleDockTab,"info");
assert.deepEqual([state.selectedUnitId,state.selectedActionCode,state.stagedPayload],[b.id,"light_wall",{chainTarget:c.id}]);
state.rightRailCollapsed=true;
inspectBoardUnit(c,{openInfo:false});
assert.equal(inspectedUnit(),c);
""")

    def test_prompt_changes_keep_order_buttons_stable_until_turn_changes(self):
        self.run_js("""
function node() {
  return {dataset:{},classList:{toggle(){}}, children:[], setAttribute(){},
    append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items}};
}
const els = {};
globalThis.document = {getElementById:id=>els[id]??=node(),createElement:node};
renderTurnBar();
const first=els["turn-track"].children[0];
assert.equal(first.dataset.unitId,"a");
assert.equal(els["turn-phase"].textContent,"连锁中");
state.battle.pending_damage_choice={};
renderTurnBar();
assert.equal(els["turn-phase"].textContent,"选择中");
assert.equal(first,els["turn-track"].children[0]);
state.battle.pending_damage_choice=state.battle.pending_chain=null;
state.battle.turn_preview.shift(); state.battle.turn_number++;
renderTurnBar();
assert.equal(els["turn-track"].children[0].dataset.unitId,"b");
assert.equal(els["turn-phase"].textContent,"你的回合");
state.room.tutorial = {lesson_id:"aim",completed_at:1234};
els["turn-order"].hidden=false;
renderTurnBar();
assert.equal(els["turn-order"].hidden,true);
assert.equal(els["turn-track"].children.length,0);
assert.match(els["turn-number"].textContent,/本关完成/);
assert.match(els["turn-phase"].textContent,/仅供查看/);
state.battle.winner=1;
renderTurnBar();
assert.equal(els["turn-bar"].hidden,false);
delete state.battle.winner;
state.room.tutorial.completed_at=null;
renderTurnBar();
assert.equal(els["turn-track"].children[0].dataset.unitId,"b");
assert.equal(els["turn-phase"].textContent,"你的回合");
state.replayMode=true;
renderTurnBar();
assert.equal(els["turn-phase"].textContent,"回放中");
state.battle.winner=1;
renderTurnBar();
assert(els["turn-bar"].hidden);
assert.equal(els["turn-list"].children.length,0);
""")

    def test_round_tip_survives_replaced_chess_counter_and_touch_release(self):
        self.run_js("""
const tip = {id:"round-rule-tooltip", hidden:true, style:{}, offsetWidth:300, offsetHeight:145};
const handlers = {};
globalThis.window = {innerWidth:360,innerHeight:740,addEventListener(){},removeEventListener(){}};
let refresh;
globalThis.ResizeObserver = class {
  constructor(callback) {refresh=callback;}
  observe() {}
  disconnect() {}
};
const label = {dataset:{roundLimit:"30"}, isConnected:true,
  closest(selector){return selector==="[data-round-limit]" ? this : null;},
  getBoundingClientRect(){return {top:20,bottom:42,left:8,right:92};},
  setAttribute(){},removeAttribute(){}};
const chess = {...label, dataset:{roundLimit:"30",chessVerdict:"数量相同则随机判胜，败方扣 1 血。"}};
globalThis.document = {
  getElementById:id=>id===tip.id ? tip : null,
  elementFromPoint:()=>chess,
  addEventListener(type,handler){handlers[type]=handler;}
};
bindTurnBar();
handlers.pointerover({pointerType:"mouse",target:label});
assert(!tip.hidden);
assert.match(tip.textContent,/第 30 轮.*存活单位.*并列.*随机/s);
assert.doesNotMatch(tip.textContent,/扣血/);
handlers.pointerover({pointerType:"mouse",target:null});
assert(tip.hidden);
handlers.pointerdown({pointerType:"touch",target:chess,x:50,y:30});
handlers.pointerleave({pointerType:"touch"});
assert(!tip.hidden);
assert.match(tip.textContent,/扣 1 血/);
const next = {...chess};
document.elementFromPoint=()=>next;
chess.isConnected=false;
refresh();
assert(!tip.hidden);
handlers.pointerdown({pointerType:"touch",target:next});
assert(tip.hidden);
""")

    def test_full_round_clock_survives_chain_additional_turn_and_legacy_replay(self):
        self.run_js("""
function node() {
  return {dataset:{},classList:{toggle(){}}, children:[], setAttribute(){},
    append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items}};
}
const els = {};
globalThis.document = {getElementById:id=>els[id]??=node(),createElement:node};
const battle = state.battle;
Object.assign(battle, {turn_number:115, round_limit:30, round_number:29, rounds_remaining:2});
renderTurnBar();
assert.equal(els['turn-number'].textContent,'第 29/30 轮');
for (const id of ['turn-number','turn-remaining','turn-limit']) {
  assert.equal(els[id].dataset.roundLimit,'30');
  assert(!els[id].title);
}
assert.equal(els['turn-remaining'].textContent,'剩 2 轮');
assert.equal(els['turn-phase'].textContent,'连锁中');
assert.match(els['turn-round-rule'].textContent,/含本轮.*存活单位.*召唤物.*随机/);
battle.pending_chain = null;
battle.turn_number++;
battle.turn_preview[0].extra = true;
renderTurnBar();
assert.equal(els['turn-remaining'].textContent,'剩 2 轮');
delete battle.rounds_remaining;
battle.round_number++;
renderTurnBar();
assert.equal(els['turn-number'].textContent,'第 30/30 轮');
assert.equal(els['turn-remaining'].textContent,'最后一轮');
assert.match(els['turn-limit'].textContent,/最后一轮/);
state.replayMode = true;
delete battle.round_limit;
Object.assign(battle, {turn_number:45, turn_timeout_limit:50});
renderTurnBar();
assert.equal(els['turn-number'].textContent,'第 45 / 50 回合');
for (const id of ['turn-number','turn-remaining','turn-limit']) {
  assert(!('roundLimit' in els[id].dataset));
}
assert(els['turn-round-rule'].hidden && els['turn-remaining'].hidden);
assert.equal(els['turn-phase'].textContent,'回放中');
""")
