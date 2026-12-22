"""Area previews must select whole server patterns without changing the payload."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class RangeShapesTests(unittest.TestCase):
    def run_js(self, script, data=None):
        setup = """
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {rangeShapes} from "./static/tactical/range-shapes.js";
const data = JSON.parse(readFileSync(0, "utf8"));
const p = (x, y) => ({x, y});
const skill = {kind:"skill", preview:{selection:{mode:"pattern_cells"}}};
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", setup + script], cwd=ROOT,
            input=json.dumps(data), timeout=8, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_breath_keeps_clipped_cells_and_the_exact_declared_target(self):
        battle = Battle(width=8, height=8)
        actor, enemy = create_hero("excel_r364", 1), create_hero("elite_soldier", 2)
        battle.add_unit(actor, Position(3, 3))
        battle.add_unit(enemy, Position(5, 3))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        breath = actor.get_skill("dragon_breath")
        center = breath.preview(battle, actor)
        actor.position = Position(0, 0)
        corner = breath.preview(battle, actor)
        actor.position = Position(3, 3)
        cells = self.run_js("""
const [center, corner] = data;
const plan = rangeShapes({preview:center}, center.selection.patterns, [p(3,3)]);
assert.deepEqual(plan.at(p(3,3)), []);
assert.deepEqual(plan.at(p(2,2), .4, .4)[0], [p(2,2),p(2,3),p(3,2)]);
const edge = rangeShapes({preview:corner}, corner.selection.patterns, [p(0,0)]);
assert.deepEqual(edge.at(p(0,1))[0], [p(0,1)]);
assert.deepEqual(edge.at(p(0,1), 0, .4)[0], [p(0,1),p(0,2)]);
for (const pattern of corner.selection.patterns) {
  for (const cell of pattern) assert(edge.at(cell).includes(pattern));
}
console.log(JSON.stringify(plan.at(p(4,3), .4, .4)[0]));
""", [center, corner])
        queued = battle.build_queued_action({
            "type": "skill", "unit_id": actor.unit_id, "skill_code": breath.code,
            "cells": json.loads(cells),
        })
        self.assertEqual(queued.payload["declared_area_cells"], json.loads(cells))
        self.assertEqual(queued.target_unit_ids, [enemy.unit_id])

    def test_drag_prefers_both_ends_and_does_not_change_the_next_hover(self):
        self.run_js("""
const a = [p(0,0),p(1,1),p(2,2)];
const b = [p(2,2),p(3,1),p(4,0)];
const c = [p(2,2),p(3,2),p(4,2)];
const options = Object.freeze([a,b,c]);
const plan = rangeShapes(skill, options);
assert.deepEqual(plan.at(p(2,2), .4, -.4), [c,b,a]);
assert.equal(plan.at(p(2,2), .4, -.4, p(0,0))[0], a);
assert.equal(plan.at(p(2,2), .4, -.4, p(7,7))[0], c);
assert.deepEqual(plan.at(p(2,2), .4, -.4), [c,b,a]);
assert.equal(plan.at(p(2,2), -.4, -.4)[0], a);
assert.deepEqual(plan.at(p(5,2)), []);
""")

    def test_area_shift_preserves_grip_and_all_cells_or_rejects_the_drop(self):
        self.run_js("""
const box = (x,y) => Array.from({length:9},(_,i) => p(x+i%3,y+Math.floor(i/3)));
const original = box(1,1);
const right = box(2,1).reverse();
const clipped = box(3,1).filter(c => c.x < 5);
const plan = rangeShapes(skill, [original, right, clipped]);
for (const grip of original) {
  const destination = p(grip.x+1,grip.y);
  assert.equal(plan.shifted(original,grip,destination),right);
  assert.equal(plan.shifted(right,destination,grip),original);
}
assert.equal(plan.shifted(original,p(2,2),p(2,2)),original);
assert.equal(plan.shifted(original,p(1,1),p(3,1)),null);
assert.equal(plan.shifted(original,p(2,2),p(8,8)),null);
assert.equal(plan.shifted(clipped,p(3,1),p(2,1)),null);
const line = [p(0,0),p(1,1),p(2,2)];
const rotated = [p(1,2),p(2,1),p(3,0)];
assert.equal(rangeShapes(skill,[line,rotated]).shifted(line,p(1,1),p(2,1)),null);
assert.deepEqual(original,box(1,1));
""")

    def test_missile_direction_previews_follow_exact_server_payload_and_never_auto_submit(self):
        battle = Battle(width=10, height=10)
        actor = create_hero("jade", 1)
        enemy = create_hero("elite_soldier", 2)
        ally = create_hero("elite_soldier", 1)
        battle.add_unit(actor, Position(4, 4))
        battle.add_unit(enemy, Position(5, 4))
        battle.add_unit(ally, Position(5, 5))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_battle()
        output = self.run_js("""
import { state } from "./static/core/state.js";
import { selectedAction } from "./static/tactical/vfx.js";
import { selectionBrush } from "./static/tactical/selection-brush.js";
import { rangeDirections } from "./static/tactical/range-picker.js";
import { stagedPatternCells, canCompleteTargetSelection } from "./static/tactical/targeting.js";
Object.assign(state,{battle:data.battle, selectedUnitId:data.actor, selectedActionCode:"missile",
  screen:"battle",room:{viewer_player_id:1}});
const action = selectedAction();
const brush = selectionBrush(action);
const anchor = p(5,4);
const plan = brush.shapes;
const choices = plan.at(anchor);
const directions = rangeDirections(choices,anchor);
assert.deepEqual(directions.map(d => d.heading.name), ["左上","右上","左下","右下"]);
assert.equal(choices[0], directions[1].cells);
assert.equal(plan.at(anchor,-.04,.02)[0],choices[0]);
assert.equal(plan.at(anchor,-.4,.4)[0],directions[2].cells);
assert.equal(plan.at(anchor,.4,-.4,p(4,5))[0],directions[2].cells);
assert.deepEqual(stagedPatternCells(), []);
brush.apply(choices[0]);
const shifted = plan.shifted(stagedPatternCells(),p(6,3),p(6,4));
assert.equal(shifted,directions[3].cells);
assert.deepEqual(stagedPatternCells(),choices[0]);
assert.equal(plan.coverage(shifted).risk,1);
assert.equal(plan.shifted(shifted,p(5,4),p(9,9)),null);
assert.deepEqual(stagedPatternCells(),choices[0]);
const staged = [];
for (const {cells} of directions) {
  brush.apply(cells);
  assert.deepEqual(stagedPatternCells(),cells);
  assert(canCompleteTargetSelection());
  const coverage = plan.coverage(cells);
  staged.push({cells, risk:coverage.risk, enemies:coverage.enemies, self:coverage.self, allies:coverage.allies});
}
brush.apply([]);
assert(!canCompleteTargetSelection());
console.log(JSON.stringify(staged));
""", {"battle": battle_state_for_viewer(battle, 1), "actor": actor.unit_id})
        for staged in json.loads(output):
            queued = battle.build_queued_action({
                "type": "skill", "unit_id": actor.unit_id, "skill_code": "missile",
                "cells": staged["cells"],
            })
            targets = set(queued.target_unit_ids)
            self.assertEqual(staged["enemies"], int(enemy.unit_id in targets))
            self.assertEqual(staged["allies"], int(ally.unit_id in targets))
            self.assertEqual(staged["self"], actor.unit_id in targets)
            self.assertEqual(staged["risk"], len(targets & {actor.unit_id, ally.unit_id}))

    def test_visible_area_respects_allowed_targets_and_deduplicates_large_mounts(self):
        self.run_js("""
import { state } from "./static/core/state.js";
import { rangeCoverage, rangeDirections } from "./static/tactical/range-picker.js";
const actor = {id:"a",player_id:1,name:"Caster",position:p(3,2),statuses:[]};
const ally = {...actor,id:"b",position:p(2,2)};
const mount = {...actor,id:"m",player_id:2,position:p(2,3),occupied_cells:[p(2,3),p(3,3)]};
const rider = {...mount,id:"r",mounted_on_unit_id:"m"};
const hidden = {...mount,id:"h",statuses:[{name:"隐身"}]};
state.battle = {units:[actor,ally,mount,rider,hidden]};
const cells = [p(2,2),p(3,2),p(2,3),p(3,3)];
const view = rangeCoverage(skill,actor)(cells);
assert.equal(view.enemies,1);
assert.equal(view.allies,1);
assert.equal(view.risk,0);
assert.equal(view.labels.size,3);
const spray = rangeCoverage({...skill,description:"无伤害，实际命中者获得永久毒蛇计数点。"},actor)(cells);
assert.equal(spray.risk,0);
assert.equal(spray.enemies,1);
assert.equal(spray.self,true);
const restricted = rangeCoverage({kind:"attack",preview:{target_unit_ids:["m","h"]}},actor)(cells);
assert.equal(restricted.enemies,1);
assert.equal(restricted.allies,0);
assert(!restricted.self);
assert.equal(restricted.risk,0);
const clipped = [[p(0,0)],[p(0,0),p(1,0)],[p(0,0),p(0,1)]];
assert.deepEqual(rangeDirections(clipped,p(0,0)).map(d=>d.heading.name),["居中","右","下"]);
assert.deepEqual(rangeDirections([...clipped,[p(0,0),p(0,1),p(0,2)]],p(0,0)),[]);
""")

    def test_footprint_can_return_to_one_cell_without_reinterpreting_direction_options(self):
        self.run_js("""
import {rectangleOptions} from './static/tactical/range-shapes.js';
const options = [{code:"1x1@0,0"}, {code:"2x1@0,0",disabled:true}];
const cells_by_option = {"1x1@0,0":[p(0,0)], "2x1@0,0":[p(0,0),p(1,0)]};
const selection = {mode:"option",options,cells_by_option};
const plan = rectangleOptions(selection);
assert.equal(plan.byArea.get(plan.at(p(0,0))[0]).code,"1x1@0,0");
assert.deepEqual(plan.at(p(1,0)),[]);
assert.equal(rectangleOptions({...selection,requires_unit:true}),null);
assert.equal(rectangleOptions({...selection,options:[{code:"nw"}],cells_by_option:{nw:[p(0,0)]}}),null);
assert.equal(rectangleOptions({...selection,cells_by_option:{"1x1@0,0":[p(1,0)]}}),null);
""")

    def test_free_picks_sparse_enumeration_and_ordered_paths_stay_manual(self):
        self.run_js("""
const a = p(0,0), b = p(1,0), c = p(0,1);
assert.equal(rangeShapes(skill, []), null);
assert.equal(rangeShapes(skill, [[a],[b]]), null);
assert.equal(rangeShapes(skill, [[a,b],[a,c],[b,c]]), null);
assert.equal(rangeShapes(skill, [[a,b],[a,p(3,0)]]), null);
assert.equal(rangeShapes(skill, [[a,b,c]]), null);
for (const selection of [{required_cells:2}, {ordered:true}]) {
  assert.equal(rangeShapes({preview:{selection}}, [[a,b]]), null);
}
assert.equal(rangeShapes({preview:{pattern_destinations:[{}]}}, [[a,b]]), null);
assert.equal(rangeShapes({kind:"move"}, [[a,b]]), null);
""")
