"""Exercise active and reaction skill clicks on overlapping rider and mount tokens."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js required for the player view")
class MountedSkillInputTests(unittest.TestCase):
    def test_use_only_previewed_targets_on_the_clicked_seat(self):
        script = r"""
import assert from "node:assert/strict";
import {registerHooks} from "node:module";

// Keep live targeting, staging and selection. Replace only rendering and network submission.
registerHooks({resolve(specifier, context, next) {
  const result = next(specifier, context);
  if (!context.parentURL?.endsWith("/board-input.js")) return result;
  const stub = result.url.endsWith("/core/render.js") ? "export function render(){}" :
    result.url.endsWith("/tactical/room-api.js") ?
      "export function performAction(payload){ globalThis.sent = payload; }" : "";
  if (!stub) return result;
  const module = "export * from " + JSON.stringify(result.url) + "; " + stub;
  return {url:"data:text/javascript," + encodeURIComponent(module), shortCircuit:true};
}});
const {onBoardClick} = await import("./static/tactical/board-input.js");
const {state} = await import("./static/core/state.js");
const {skillTargetAtCell} = await import("./static/tactical/targeting.js");
const unit = (id, x) => ({id, player_id:1, statuses:[], position:{x,y:3}});
const actor = unit("caster", 1), first = unit("first", 2), rider = unit("rider", 3);
const ship = unit("ship", 2);
ship.occupied_cells = [first.position, rider.position];
ship.ridden_by_unit_id = first.id;
first.mounted_on_unit_id = rider.mounted_on_unit_id = ship.id;
const preview = {target_unit_ids:[ship.id], requires_target:true, cells:ship.occupied_cells};
const skill = {kind:"skill", code:"heal", available:true, timing:"active", target_mode:"unit", preview};
const bundle = {unit_id:actor.id, actions:{actions:[skill]}};
Object.assign(state, {screen:"battle", room:{viewer_player_id:1}, selectedUnitId:actor.id,
  selectedActionCode:skill.code, battle:{input_player:1, board:{width:8,height:8},
    units:[actor,first,rider,ship],active_units:[bundle,{unit_id:rider.id}]}});
onBoardClick(3,3,rider);
assert.equal(sent.target_unit_id,ship.id);
assert.equal(sent.unit_id,actor.id);
assert.equal(sent.x,3);
preview.target_unit_ids.push(rider.id);
onBoardClick(3,3,rider);
assert.equal(sent.target_unit_id,rider.id);
assert.equal(skillTargetAtCell(skill,new Set([first.id]),ship,[ship,rider]),ship);
assert.equal(skillTargetAtCell(skill,new Set([rider.id]),ship,[ship,rider]),rider);

state.battle.pending_chain = {current_unit_id:actor.id};
bundle.reactions = {actions:[{action_code:"protect",action_type:"skill",preview}]};
state.selectedActionCode = "protect";
preview.target_unit_ids = [ship.id];
onBoardClick(3,3,rider);
assert.equal(state.stagedPayload.chainTarget.target_unit_id,ship.id);
state.stagedPayload = null;
preview.selection = {mode:"multi_unit", min_targets:1, max_targets:2};
onBoardClick(3,3,rider);
assert.deepEqual(state.stagedPayload.targetUnitIds,[ship.id]);
onBoardClick(2,3,first);
assert.equal(state.stagedPayload,null);

state.battle.pending_chain = null;
delete preview.selection;
state.selectedActionCode = "";
onBoardClick(3,3,rider);
assert.equal(state.inspectedUnitId,rider.id);
assert.equal(state.selectedUnitId,rider.id);
state.battle.active_units[1].actions = bundle.actions;
state.selectedActionCode = skill.code;
preview.target_unit_ids = [rider.id,ship.id];
onBoardClick(3,3,rider);
assert.equal(sent.unit_id,rider.id);
assert.equal(sent.target_unit_id,rider.id);
state.selectedUnitId = actor.id;
state.selectedActionCode = "attack";
bundle.actions.actions = [{kind:"attack",code:"attack",available:true,preview}];
onBoardClick(3,3,rider);
assert.equal(sent.type,"attack");
assert.equal(sent.target_unit_id,rider.id);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=Path(__file__).resolve().parents[1], timeout=8,
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
