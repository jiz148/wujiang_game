"""Player-only input and public history. No room service or local account needed."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js required for battle controls")
class BattleControlTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import { state } from './static/core/state.js';
import { previousTargetStep, holdingBoardChoice, bindBattleControls, updateActionSwitch }
  from './static/tactical/battle-controls.js';
import { recentActions } from './static/tactical/action-recap.js';
const p = (x,y) => ({x,y});
""" + checks], cwd=Path(__file__).resolve().parents[1], timeout=8, capture_output=True,
            text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_undo_keeps_prior_choices_and_large_move_prefix(self):
        self.run_js("""
const retreat = Object.freeze({retreatCell:p(1,1),targetUnitId:"t"});
assert.deepEqual(previousTargetStep(retreat),{retreatCell:p(1,1)});
assert.deepEqual(previousTargetStep({path:[p(3,4),p(4,5)]}),{path:[p(3,4)]});
assert.equal(previousTargetStep({path:[p(3,4)]}),null);
assert.deepEqual(previousTargetStep({cell:p(5,5),direction:{dx:-1,dy:0},paymentCode:"magic"}),
  {cell:p(5,5),paymentCode:"magic"});
assert.deepEqual(previousTargetStep({targetUnitId:"t",optionCode:"bind"}),{targetUnitId:"t"});
assert.deepEqual(previousTargetStep({ravenIds:["a","b"],crowTargetId:"foe"}),
  {ravenIds:["a"],crowTargetId:"foe"});
assert.equal(previousTargetStep({chainTarget:p(3,4)}),null);
assert.equal(previousTargetStep({placements:[]}),undefined);
""")

    def test_open_switch_does_not_change_draft_and_new_input_expires_hold(self):
        self.run_js("""
const handlers = {};
function node(id) {
  return {isConnected:true, addEventListener(k,fn){handlers[id+k]=fn},
    closest(){return true},setAttribute(k,v){this[k]=v}};
}
const stage = node("stage"), swap = node("swap");
globalThis.document = {...node("doc"),getElementById:id=>id==="board-stage"?stage:swap};
globalThis.window = node("win");
const actions = ["one","two"].map(code=>({kind:"skill",code,available:true,timing:"active",
    preview:{requires_target:true,selection:{mode:"pattern_cells"}}}));
const draft = {cells:[p(2,2)]};
Object.assign(state,{screen:"battle",selectedUnitId:"a",selectedActionCode:"one",stagedPayload:draft,
  battle:{input_player:1,turn_number:2,active_units:[{unit_id:"a",actions:{actions}}]},
  room:{viewer_player_id:1,room_id:"R",input_version:"m:1"}});
bindBattleControls(()=>updateActionSwitch(true,actions));
assert.equal(updateActionSwitch(true,actions),false);
handlers.swapclick({detail:1});
assert.equal(updateActionSwitch(true,actions),true);
assert.equal(state.stagedPayload,draft);
state.room.input_version = "m:2";
assert.equal(updateActionSwitch(true,actions),false);
const down = {target:node("piece"),button:0,isPrimary:true,pointerId:2};
handlers.stagepointerdown(down);
assert(holdingBoardChoice());
handlers.winpointerup(down);
assert(!holdingBoardChoice());
handlers.stagepointerdown(down);
state.room.input_version = "m:3";
assert(!holdingBoardChoice());
state.battle.pending_chain = {current_unit_id:"a"};
updateActionSwitch(true,actions);
assert(swap.hidden);
""")

    def test_room_polls_preserve_choice_hover_until_the_actual_prompt_changes(self):
        self.run_js("""
const {applyRoomPayload} = await import('./static/tactical/room-api.js');
const {actionByCode} = await import('./static/tactical/vfx.js');
globalThis.window = {location:{hash:"#battle",search:"?room=R"},clearTimeout};
globalThis.document = {getElementById:()=>null,querySelector:()=>null};
const room = {room_id:"R", match_id:"m", viewer_player_id:1, input_version:"m:1"};
const battle = {board:{width:8,height:8},input_player:1,units:[{id:"u",position:p(1,2)}],
  active_units:[{unit_id:"u",actions:{actions:[]}}],visual_events:[],logs:[]};
const poll = () => applyRoomPayload(structuredClone({room,battle}),{preserveScreen:true});
state.hoveredActionCode = "attack";
battle.pending_damage_choice = {kind:"required_option_selection",unit_id:"u",options:["0","1"],
  action_name:"天眼",choice_context:{option_labels:{"0":"邪神镜像能力","1":"邪神再生"}}};
poll();
assert.equal(state.hoveredActionCode,"");
state.hoveredActionCode = "required_option_1";
for (let n=0;n<6;n++) {
  room.turn_timer = {remaining:60-n};
  poll();
  assert.equal(actionByCode(state.hoveredActionCode)?.name,"邪神再生");
}
// A second question can reuse both the unit and the option index, including
// on snapshots without a public prompt_id.
battle.pending_damage_choice.choice_context.option_labels["1"] = "另一个效果";
poll();
assert.equal(state.hoveredActionCode,"");
state.hoveredActionCode = "required_option_1";
room.input_version = "m:2";
poll();
assert.equal(state.hoveredActionCode,"");
battle.pending_damage_choice = {kind:"gentleman_guard",unit_id:"u"};
poll();
state.hoveredActionCode = "gentleman_guard_protect";
poll();
assert.equal(actionByCode(state.hoveredActionCode)?.code,"gentleman_guard_protect");
battle.pending_damage_choice = null;
poll();
assert.equal(state.hoveredActionCode,"");
""")

    def test_recap_yields_to_chain_even_before_responder_is_known(self):
        self.run_js("""
const { renderActionRecap } = await import('./static/tactical/action-recap.js');
const list = {dataset:{}, children:[], querySelector(){}, replaceChildren(){this.children=[];},
  append(btn){this.children.push(btn);}};
globalThis.document = {createElement:()=>({dataset:{},setAttribute(){}}),
  getElementById:id=>id==="recent-actions" ? list : null};
state.room = {viewer_team_id:1};
state.screen = "battle";
state.battle = {board:{width:4,height:4},units:[],visual_events:[
  {id:7,kind:"move",actor_id:"a",source_cell:p(1,2),target_cells:[p(2,2)]}]};
for (const chain of [null,{}, {current_unit_id:"u"},null]) {
  state.battle.pending_chain = chain;
  renderActionRecap();
  assert.equal(list.hidden, Boolean(chain));
  assert.equal(list.children.length,chain ? 0 : 1);
}
""")

    def test_history_uses_original_public_cells_and_never_guesses_moved_targets(self):
        self.run_js("""
const events = [1,2,3,4].map(id=>({kind:"skill",id,display_name:"导弹",actor_id:"a",
  source_cell:p(1,1),target_unit_ids:["t"],target_cells:[p(2,1),p(3,1),p(-1,1),p(8,2)]}));
events.push({id:5,kind:"attack",actor_id:"a",target_unit_ids:["t"]});
const battle = {board:{width:8,height:8},visual_events:events,units:[
  {id:"a",name:"翡翠",position:p(6,6)}, {id:"t",name:"精兵",position:p(7,7)}]};
const items = recentActions(battle,1);
assert.deepEqual(items.map(i=>i.id),["4","3","2"]);
assert.match(items[0].text,/翡翠.*导弹.*精兵/);
assert.deepEqual(items[0].source,p(1,1));
assert.deepEqual(items[0].cells,[p(2,1),p(3,1)]);
assert.equal(events[0].target_cells.length,4);
assert.deepEqual(recentActions(null,1),[]);
""")
