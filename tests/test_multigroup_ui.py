"""Room, individual BP and battle UI use seat IDs and faction IDs separately."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "requires Node for ES module tests")
class MultigroupUiTests(unittest.TestCase):
    def test_four_seats_three_teams_and_individual_draft(self):
        script = r"""
import assert from "node:assert/strict";
import {state} from "./static/core/state.js";

function node(tag = "div") {
  const classes = new Set();
  return {
    tag, children:[], dataset:{}, listeners:{}, className:"",
    get childElementCount() { return this.children.length; },
    classList:{
      add(...names) { for (const name of names) classes.add(name); },
      remove(...names) { for (const name of names) classes.delete(name); },
      toggle(name, on) { if (on) classes.add(name); else classes.delete(name); },
      contains:name => classes.has(name)
    },
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; },
    setAttribute(name,value) { this[name] = String(value); },
    addEventListener(type, fn) { this.listeners[type]=fn; },
    closest() { return this; }, querySelector() { return null; }
  };
}
const nodes = new Map();
function $(id) {
  if (id === "room-overflow" || id === "autochess-panel") return null;
  if (!nodes.has(id)) nodes.set(id,node());
  return nodes.get(id);
}
function walk(n) { return [n, ...(n.children || []).flatMap(walk)]; }
function text(n) { return walk(n).map(c => typeof c === "string" ? c : c.textContent || "").join(" "); }
function byClass(n, name) { return walk(n).filter(c => c.className?.split(" ").includes(name)); }
globalThis.window = {addEventListener(){}, setInterval(){}, location:{search:"?room=TEST"}};
globalThis.document = {body:node(), addEventListener(){}, createElement:node,
  querySelector:()=>null, getElementById:$};
globalThis.localStorage = globalThis.sessionStorage = {getItem:()=>""};
const {renderRoomPanels, renderHeader} = await import("./static/core/events.js");
const {roomTeamFormat} = await import("./static/tactical/teams.js");
const {renderBpPanel} = await import("./static/tactical/bp-ui.js");
const {renderRoomSetupDialog} = await import("./static/tactical/room-lobby.js");
const {renderBattleTurnBanner, battleWinnerLabel, renderRoomActionButtons}
  = await import("./static/tactical/battle-ui.js");
const {canInteract, viewerHasTurn} = await import("./static/core/net.js");
const {describeCombatAction} = await import("./static/tactical/combat-cues.js");

const seats = [3,1,3,4].map((team_id, i) => ({
  team_id, player_id:i+1, team_name:["红队","蓝队","绿队","紫队"][team_id-1],
  occupied:true, is_human:true, name:"玩家"+(i+1), controller_type:"human", random_quota:1
}));
const bp = {
  individual:true, participants:seats.map(s => ({id:s.player_id, team_id:s.team_id, name:s.name})),
  captains:{1:1,2:2,3:3,4:4}, total_levels:{1:1,2:4,3:10,4:5}, level_cap:15,
  wins:{1:2,3:5,4:1}, format:"full", phase:"closed", pool_size:388
};
state.room = {mode:"bp", room_id:"TEST", status:"lobby", viewer_player_id:1,
  viewer_team_id:3, viewer_is_host:true, seats, seat_count:4, seat_count_max:4, team_ids:[1,3,4], bp};
state.heroes = [{name:"甲",code:"a",level:1},{name:"乙",code:"b",level:10}];
state.screen = "draft";
state.playerToken = "test";
renderRoomPanels();
assert.equal($("room-team-format").textContent, "1v2v1");
assert.equal($("add-seat").classList.contains("hidden"), false);
assert.equal($("add-seat").disabled, true);
assert.match($("room-bp-rule-label").textContent, /普通战场.*388/);
const select = walk($("seat-cards")).find(n => n.dataset?.seatTeam === "3");
assert.deepEqual(select.children.map(o=>o.value), ["1","2","3","4"]);
assert.equal(select.children.find(o=>o.selected).textContent, "绿队");
assert.equal(roomTeamFormat({mode:"classic",seats:[1,2,3,4].map(team_id=>({team_id}))}),"1v1v1v1");
state.roomSetupOpen = true;
state.roomSetupDraft = {mode:"bp", seatCount:"4", bpFormat:"tier", bpTierPool:[1,10]};
renderRoomSetupDialog();
assert.equal($("room-seat-count-input").max,"4");
assert.equal($("bp-rule-control").classList.contains("hidden"),true);
assert.match($("bp-pool-size-note").textContent,/三分之二/);
state.roomSetupOpen = false;
state.room.mode = "random";
state.room.random_roster_size = 3;
renderRoomPanels();
assert.equal(walk($("seat-cards")).filter(n=>n.dataset?.seatQuota && n.max==="3").length,4);

state.room.status = state.room.mode = "bp";
Object.assign(bp,{phase:"draft",step_index:1,step_count:8,current_kind:"pick",
  current_team_id:3,actions:[{team_id:1,kind:"pick",hero_code:"a"}]});
renderBpPanel();
const panel = $("bp-panel");
assert.match(text(panel), /等待 玩家3 选取/);
assert.equal(byClass(panel,"is-multiplayer").length,1);
assert.equal(byClass(panel,"bp-player-history").length,4);
const green = byClass(panel,"is-team-3");
assert.equal(green.length,2);
assert.match(text(green[0]),/玩家1.*胜场 5.*已用 1\/15.*甲/);
assert.match(text(green[1]),/玩家3.*胜场 5.*已用 10\/15.*已选取 0/);
assert.ok(green[1].className.includes("is-active"));
assert.ok(byClass(panel,"bp-commit")[0].hidden);
assert.equal(byClass(panel,"bp-skipped-bans").length,0);
assert.equal(byClass(panel,"bp-order").length,0);
bp.draft_steps = [1,3,2,4,2,4,1,3].map((participant_id, index) => ({
  participant_id, kind: index < 4 ? "pick" : "ban", round_index:null
}));
renderBpPanel();
const steps = () => byClass(panel,"bp-order__step");
assert.equal(steps().length,8);
assert.match(text(steps()[0]), /选.*我.*甲/);
assert.match(text(steps()[1]), /选.*玩家3.*当前/);
assert.match(text(steps()[4]), /禁.*玩家2.*第 5 步/);
assert.deepEqual(steps().filter(s=>s["aria-current"]==="step").map(s=>s.dataset.participant),["3"]);
assert.ok(steps().slice(0,2).every(s=>s.className.includes("is-team-3")));
const originalTrack = byClass(panel,"bp-order__track")[0];
renderBpPanel();
assert.equal(byClass(panel,"bp-order__track")[0],originalTrack);
bp.draft_steps.splice(4,1);
bp.step_count--;
bp.skipped_bans=1;
renderBpPanel();
assert.equal(steps().length,7);
assert.equal(steps()[4].dataset.participant,"4");
assert.match(text(panel),/无可禁用武将.*跳过 1 次禁用/);
bp.skipped_bans=3;
renderBpPanel();
assert.equal(byClass(panel,"bp-skipped-bans").length,1);
assert.match(text(panel),/跳过 3 次禁用/);
assert.match(text(panel),/等待 玩家3 选取/);
bp.show_win_count = false;
renderBpPanel();
assert.equal(byClass(panel,"bp-side__wins").length,0);
assert.equal(bp.wins[3],5);
assert.ok(byClass(panel,"bp-commit")[0].hidden);
bp.show_win_count = true;
bp.phase = "review";
renderBpPanel();
assert.equal(steps().length,7);
assert.ok(steps().every(s=>!s["aria-current"]));
assert.match(text(panel),/跳过 3 次禁用/);
bp.phase = "assign";
bp.picks = {1:["a"],2:[],3:["b"],4:[]};
bp.team_ai = {1:false,2:false,3:false,4:true};
renderBpPanel();
assert.equal(steps().length,0);
assert.equal(byClass(panel,"bp-side__wins").length,4);
assert.match(text(panel),/跳过 3 次禁用/);
bp.skipped_bans=0;
renderBpPanel();
assert.equal(byClass(panel,"bp-skipped-bans").length,0);
const switches = walk(panel).filter(n=>n.type==="checkbox");
assert.equal(switches.length,4);
assert.deepEqual(switches.filter(n=>!n.disabled).map(n=>n["aria-label"]),["绿队 · 席位 1交给 AI"]);

state.screen="battle"; state.room.status="battle"; state.room.active_seat_id=3;
state.battle={units:[
  {id:"a",name:"甲",player_id:3,owner_seat_id:3},
  {id:"b",name:"乙",player_id:4,owner_seat_id:4}],
  active_turn_unit_id:"a",active_player:3,active_turn_unit_name:"甲",input_player:3,
  next_turn_player_id:4,next_turn_unit_id:"b",next_turn_unit_name:"乙"};
renderBattleTurnBanner(); renderHeader();
assert.match(text($("battle-turn-banner")), /绿队 · 席位 3/);
assert.match(text($("board-caption")), /紫队 · 席位 4/);
assert.equal(canInteract(),false);
state.battle.active_units=[{unit_id:"instant"}];
assert.equal(canInteract(),true);
assert.equal(viewerHasTurn(),false);
state.battle.pending_chain={current_unit_id:"a"};
assert.equal(canInteract(),false);
state.room.active_seat_id=1;
assert.equal(canInteract(),true);
state.room.can_surrender=false;
renderRoomActionButtons();
assert.ok($("surrender-battle").disabled);
assert.equal(battleWinnerLabel({winner:4},state.room),"玩家4");
assert.equal(battleWinnerLabel({winner:3},{mode:"classic",seats}),"绿队");
assert.equal(battleWinnerLabel({winner:3},state.room),"绿队（玩家1、玩家3）");
const event = {actor_id:"a",target_unit_ids:["b"],kind:"attack"};
state.battle.units[1].name="甲";
state.battle.team_ids=[1,3,4];
assert.match(describeCombatAction(event,state.battle,1).text,/绿队·甲.*紫队·甲/);
state.battle.units[1].player_id=3;
assert.match(describeCombatAction(event,state.battle,1).text,/席位 3·甲.*席位 4·甲/);
"""
        subprocess.run(["node", "--input-type=module", "-e", script], check=True,
                       cwd=Path(__file__).resolve().parents[1], timeout=6)
