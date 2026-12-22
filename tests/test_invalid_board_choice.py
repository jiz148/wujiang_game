"""Invalid clicks in a live selection must leave the draft intact."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js required for the player view")
class InvalidBoardChoiceTests(unittest.TestCase):
    def test_move_and_chain_limits_use_one_local_dismissible_hint(self):
        script = """
import assert from 'node:assert/strict';
import {onBoardClick} from './static/tactical/board-input.js';
import {state} from './static/core/state.js';

const markers = [];
const rect = (left,top,width,height)=>({left,top,width,height,right:left+width,bottom:top+height});
const nodes = {
  'board-stage': {clientLeft:0, clientTop:0, clientWidth:300, append:n=>markers.push(n),
    getBoundingClientRect:()=>rect(10,20,300,220)},
  board:{querySelector:()=>({getBoundingClientRect:()=>rect(280,210,30,30)})},
  'selection-tools':{offsetWidth:160,getBoundingClientRect:()=>rect(150,165,160,40)}
};
globalThis.window = new EventTarget();
globalThis.document = {
  getElementById:id=>nodes[id],
  createElement:()=>({style:{},offsetWidth:130,offsetHeight:28,setAttribute(){},
    append(n){this.label=n},remove(){markers.splice(markers.indexOf(this),1)}})
};
const actor = {id:"actor",player_id:1,position:{x:4,y:4},statuses:[]};
const ally = {id:"friend",player_id:1,position:{x:4,y:5},statuses:[]};
const action = {code:"move",kind:"move",available:true,preview:{
  requires_target:true,cells:[{x:4,y:3}],selection:{mode:"move_path",max_steps:2}}};
const bundle = {unit_id:actor.id,actions:{actions:[action]}};
Object.assign(state,{screen:"battle",room:{viewer_player_id:1},selectedUnitId:actor.id,
  selectedActionCode:action.code,stagedPayload:{path:[{x:4,y:3}]},
  battle:{board:{width:10,height:10},input_player:1,units:[actor,ally],active_units:[bundle]}});

function reject(expected) {
  const before = structuredClone(state.stagedPayload);
  onBoardClick(9,9,null);
  assert.equal(markers.length,1);
  assert.match(markers[0].label.textContent,expected);
  assert.deepEqual(state.stagedPayload,before);
}
reject(/逐步移动/);
state.stagedPayload.path.push({x:4,y:2});
reject(/已走满/);
window.dispatchEvent(new Event("pointerdown"));
assert.equal(markers.length,0);

state.battle.pending_chain = {current_unit_id:"actor"};
bundle.reactions = {actions:[{action_code:"protect",action_type:"skill",preview:{
  target_unit_ids:["friend"],requires_target:true,
  selection:{mode:"multi_unit",min_targets:1,max_targets:1}}}]};
state.selectedActionCode = "protect";
state.stagedPayload = {targetUnitIds:[]};
reject(/高亮目标/);
state.stagedPayload.targetUnitIds.push("friend");
reject(/最多选择 1 名目标/);
window.dispatchEvent(new Event("keydown"));
assert.equal(markers.length,0);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=Path(__file__).resolve().parents[1], timeout=8,
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
