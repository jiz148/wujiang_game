"""Real player previews, drag staging and near-target confirmation layout."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.common import StealthSkill
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


@unittest.skipUnless(shutil.which("node"), "Node.js required for the player view")
class SelectionToolsTests(unittest.TestCase):
    def run_js(self, checks, hero="excel_r092", target=(8, 8)):
        battle = Battle(width=10, height=10)
        actor = create_hero(hero, 1)
        enemy = create_hero("elite_soldier", 2)
        battle.add_unit(actor, Position(4, 4))
        battle.add_unit(enemy, Position(*target))
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_battle()
        script = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {state} from './static/core/state.js';
import {selectedAction} from './static/tactical/vfx.js';
import {canCompleteTargetSelection, stagedPatternCells} from './static/tactical/targeting.js';
import {selectionBrush, strokeCells, extendStroke} from './static/tactical/selection-brush.js';
import {selectionPosition} from './static/tactical/selection-tools.js';
const [id,battle] = JSON.parse(readFileSync(0, 'utf8'));
Object.assign(state,{battle,screen:'battle',room:{viewer_player_id:1},selectedUnitId:id});
const p = (x,y)=>({x,y});
""" + checks
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=ROOT, timeout=8,
            input=json.dumps([actor.unit_id, battle_state_for_viewer(battle, 1)]),
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_mode_menu_and_confirm_follow_unit_then_clear_the_selected_area(self):
        self.run_js("""
import {placeBoardPanel, pairChoiceTools} from './static/tactical/board-panel.js';
import {setStagedPatternChoice, nextPatternSelectionCells} from './static/tactical/targeting.js';
state.selectedActionCode='lao_wave_bullet';
const action=selectedAction();
assert.deepEqual(action.preview.selection.choices.map(c=>c.code).sort(),['free','paid']);
const stage={left:16,top:95,width:1360,height:780,right:1376,bottom:875};
globalThis.document={
  getElementById:id=>id==='board-stage'?{getBoundingClientRect:()=>stage}:null,
  querySelectorAll:()=>[]
};
const panel={offsetWidth:276,offsetHeight:86,querySelector:()=>null,
  classList:{contains:c=>c==='is-choice-panel',toggle(){}},style:{setProperty(){}}};
const tools={offsetWidth:276,offsetHeight:64,style:{}};
const cells=Array.from({length:100},(_,i)=>{
  const x=i%10,y=Math.floor(i/10),left=stage.left+320+72*x,top=stage.top+72*y;
  return {dataset:{x:String(x),y:String(y)},classList:{contains:()=>false},matches:()=>i===44,
    getBoundingClientRect:()=>({left,top,right:left+64,bottom:top+64})};
});
const board={children:cells,querySelectorAll:()=>[cells[44]]};
const layout=reserved=>{
  placeBoardPanel(panel,board,cells[44],reserved);
  assert.ok(pairChoiceTools(panel,tools));
  assert.equal(panel.style.left,tools.style.left);
  assert.equal(parseFloat(tools.style.top)-parseFloat(panel.style.top),panel.offsetHeight+6);
  const left=stage.left+parseFloat(panel.style.left), top=stage.top+parseFloat(panel.style.top);
  const right=left+panel.offsetWidth, bottom=top+panel.offsetHeight+6+tools.offsetHeight;
  assert(left>=stage.left && top>=stage.top && right<=stage.right && bottom<=stage.bottom);
  for(const {x,y} of reserved){
    const r=cells[y*10+x].getBoundingClientRect();
    assert(left>=r.right || right<=r.left || top>=r.bottom || bottom<=r.top);
  }
  return {left,right,top,bottom};
};
const first=layout([]), actor=cells[44].getBoundingClientRect();
assert.equal(Math.max(first.left-actor.right,actor.left-first.right,first.top-actor.bottom,actor.top-first.bottom),16);
setStagedPatternChoice('paid');
const area=nextPatternSelectionCells(action,[]);
assert(area.length>=16);
const paid=layout(area);
setStagedPatternChoice('free');
assert.deepEqual(layout(nextPatternSelectionCells(action,[])),paid);
// A low ceiling leaves room beside the menu, but not for two rows.
stage.height=150;stage.bottom=stage.top+150;
placeBoardPanel(panel,board,cells[14]);
assert.ok(pairChoiceTools(panel,tools));
assert.equal(parseFloat(tools.style.left)-parseFloat(panel.style.left),panel.offsetWidth+6);
""", hero="excel_r033")

    def test_drag_interpolates_free_picks_and_keeps_only_distinct_legal_squares(self):
        self.run_js("""
state.selectedActionCode = "summon_leeches";
const brush = selectionBrush(selectedAction());
const draft = brush.values.slice();
assert(!brush.shapes);
for (const c of [p(4,4),p(3,3),...strokeCells(p(3,3),p(5,3)),p(5,3),p(5,4)])
  extendStroke(brush,draft,c);
assert.deepEqual(draft,[p(3,3),p(4,3),p(5,3),p(5,4)]);
assert.deepEqual(stagedPatternCells(),[]);
brush.apply(draft);
assert(!canCompleteTargetSelection());
extendStroke(brush,draft,p(5,5));
extendStroke(brush,draft,p(4,5));
brush.apply(draft);
assert.equal(draft.length,5);
assert(canCompleteTargetSelection());
assert.deepEqual(stagedPatternCells(),draft);
assert.equal(state.battle.units.length,2);
""")

    def test_rectangle_body_click_and_corner_drag_use_the_original_option(self):
        self.run_js("""
import {currentPreview, stagedOptionCode} from './static/tactical/targeting.js';
state.selectedActionCode = "carapace_expand";
const action = selectedAction();
const brush = selectionBrush(action);
assert(brush.rectangle);
const {options,cells_by_option} = action.preview.selection;
const legal = new Set(Object.values(cells_by_option).flat().map(c => c.x + "," + c.y));
assert.deepEqual(currentPreview().cellKeys, legal);
assert(!canCompleteTargetSelection());
const draft = brush.shapes.at(p(6,5))[0];
assert.deepEqual(draft, cells_by_option["3x2@4,4"]);
assert(!stagedOptionCode());
brush.apply(draft);
assert.equal(stagedOptionCode(), "3x2@4,4");
assert(canCompleteTargetSelection());
assert.deepEqual(selectionBrush(selectedAction()).values, draft);
assert.deepEqual(brush.shapes.at(p(3,3),0,0,p(6,6)), []); // oversized
assert.deepEqual(brush.shapes.at(p(4,5),0,0,p(5,5)), []); // omits original square
for (const {code} of options) {
  const cells = cells_by_option[code];
  const first = cells[0], last = cells.at(-1);
  assert(brush.shapes.at(first).includes(cells));
  for (const [a,b] of [[first,last],[last,first]]) {
    const picks = brush.shapes.at(a,0,0,b);
    assert.deepEqual(picks,[cells]);
    brush.apply(picks[0]);
    assert.equal(stagedOptionCode(), code);
    assert(canCompleteTargetSelection());
  }
}
brush.apply([]);
assert(!canCompleteTargetSelection());
assert(!stagedOptionCode());
""", "excel_r387")

    def test_dragged_path_cannot_jump_or_extend_past_a_limit(self):
        self.run_js("""
state.selectedActionCode = "move";
const brush = selectionBrush(selectedAction());
const path = [];
extendStroke(brush,path,p(6,3));
assert.deepEqual(path,[]);
extendStroke(brush,path,p(4,3));
extendStroke(brush,path,p(5,3));
assert.deepEqual(path,[p(4,3),p(5,3)]);
extendStroke(brush,path,p(4,3));
assert.deepEqual(path,[p(4,3)]);
brush.apply(path);
assert(canCompleteTargetSelection());
assert.deepEqual(state.stagedPayload.path,path);
const limit = selectedAction().preview.selection.max_steps;
for(let i=1; i<=limit; i++) extendStroke(brush,path,p(4+i,3));
assert.equal(path.length,limit);
""", "excel_r364")

    def test_ordered_selection_keeps_the_prefix_and_never_autofills(self):
        self.run_js("""
state.selectedActionCode = "ordered";
const line = [p(0,3),p(1,3),p(2,3)];
const action = {kind:"skill",code:"ordered",preview:{selection:{mode:"pattern_cells",ordered:true,patterns:[line]}}};
const brush = selectionBrush(action);
assert(!brush.shapes);
extendStroke(brush,brush.values,line[1]);
assert.deepEqual(brush.values,[]);
for(const c of line) extendStroke(brush,brush.values,c);
assert.deepEqual(brush.values,line);
assert.deepEqual(strokeCells(p(4,4),p(2,2)),[p(3,3),p(2,2)]);
""")

    def test_unit_path_geometry_does_not_disclose_hidden_occupants(self):
        battle = Battle(width=18, height=12)
        actor, target, hidden = (create_hero("excel_r297", 1), create_hero("elite_soldier", 2),
                                 create_hero("elite_soldier", 2))
        battle.add_unit(actor, Position(3, 3))
        battle.add_unit(target, Position(6, 3))
        battle.add_unit(hidden, Position(7, 3))
        battle.configure_turn_order([actor.unit_id, target.unit_id, hidden.unit_id])
        battle.start_battle()
        StealthSkill().apply_to_self(battle, hidden)
        snapshot = battle_state_for_viewer(battle, 1)
        actions = snapshot["active_units"][0]["actions"]["actions"]
        preview = next(a for a in actions if a["code"] == "sand_king_inducement")["preview"]
        self.assertNotIn(hidden.unit_id, json.dumps(preview))
        self.assertEqual(preview["target_unit_ids"], [target.unit_id])
        self.assertEqual(preview["cells"], [target.position.to_dict()])
        self.assertIn(hidden.position.to_dict(), preview["selection"]["path_cells"])
        self.assertNotIn({"x": 15, "y": 3}, preview["selection"]["path_cells"])

    def test_thread_exact_steps_can_revisit_the_origin_but_not_jump(self):
        self.run_js("""
import {setStagedUnitPathTargetId, stagedUnitPath} from './static/tactical/targeting.js';
import {pathRejectReason} from './static/tactical/selection-brush.js';
state.selectedActionCode = "hisoka_thread";
const action = selectedAction();
assert.equal(selectionBrush(action), null);
setStagedUnitPathTargetId(action.preview.target_unit_ids[0]);
const brush = selectionBrush(action);
assert.deepEqual(brush.origin,p(6,4));
assert.match(pathRejectReason(brush,[],p(9,4)),/跳格/);
assert(!extendStroke(brush,brush.values,p(9,4)));
const steps=[p(7,4),p(6,4),p(6,5)];
for (let n=0;n<steps.length;n++) {
  assert(extendStroke(brush,brush.values,steps[n]));
  brush.apply(brush.values);
  assert.equal(canCompleteTargetSelection(), n===2);
}
assert.deepEqual(stagedUnitPath(),steps);
assert(!extendStroke(brush,brush.values,p(6,6)));
action.preview.target_unit_ids = [];
assert(!canCompleteTargetSelection());
""", "excel_r156", (6,4))

    def test_seven_square_skill_cannot_repeat_or_stop_early(self):
        self.run_js("""
state.selectedActionCode = "yokai_stab";
const brush = selectionBrush(selectedAction());
const steps = [p(5,4),p(6,4),p(7,4),p(7,5),p(6,5),p(5,5),p(4,5)];
for(const c of steps){
  assert(!canCompleteTargetSelection());
  assert(extendStroke(brush,brush.values,c));
  brush.apply(brush.values);
  assert(!brush.options(brush.values).some(next => next.x===5 && next.y===4));
}
assert(canCompleteTargetSelection());
""", "excel_r084")

    gestures = """
import {bindSelectionTools, renderSelectionTools, undoSelectionStep} from './static/tactical/selection-tools.js';
const node = () => Object.assign(new EventTarget(), {
  dataset:{}, style:{}, children:[], classList:{contains:()=>false, toggle(){}, add(){}, remove(){}},
  getBoundingClientRect:()=>({width:0}), querySelector:()=>null, setAttribute(){}, prepend(){},
  append(el){this.children.push(el)}, replaceChildren(){this.children=[]},
});
const nodes = {};
const get = id => nodes[id] ??= node();
globalThis.document = Object.assign(node(), {getElementById:get, createElement:node});
globalThis.window = node();
const world = get('board-world');
world.closest = () => world;
get('board').children = Array.from({length:100}, (_,i) => ({
  getBoundingClientRect:()=>({left:i%10*50, top:Math.floor(i/10)*50, width:40, height:40}),
}));
function send(type,x,y) {
  world.dataset = p(x,y);
  const target = type==='pointerdown' ? world : document;
  target.dispatchEvent(Object.assign(new Event(type), {button:0, isPrimary:true, pointerId:1,
    clientX:x*50+20, clientY:y*50+20}));
}
"""

    def test_sand_king_path_marks_and_confirmation_follow_a_drag(self):
        self.run_js(self.gestures + """
import {setStagedUnitPathTargetId, stagedUnitPath} from './static/tactical/targeting.js';
state.selectedActionCode = "sand_king_inducement";
const action = selectedAction();
setStagedUnitPathTargetId(action.preview.target_unit_ids[0]);
const render = () => { get('complete-targeting').disabled=!canCompleteTargetSelection(); renderSelectionTools(); };
bindSelectionTools(render);
render();
const marks = () => get('selection-marks').children.map(m=>m.dataset);
assert.equal(marks()[0].trail,'起');
assert(marks().some(m=>m.nextStep==='↑'));
assert.equal(get("selection-undo").textContent,"换目标");
send("pointerdown",8,8);
send("pointermove",8,5);
assert.deepEqual(stagedUnitPath(),[]);
assert.equal(marks()[3].trail,'3');
assert(get('complete-targeting').disabled);
send("pointerup",8,4);
assert.deepEqual(stagedUnitPath(),[p(8,7),p(8,6),p(8,5),p(8,4)]);
assert.equal(marks()[4].trail,'4终');
assert(!get('complete-targeting').disabled);
assert(undoSelectionStep());
assert(get('complete-targeting').disabled);
assert(!marks().some(m=>m.trail?.includes('终')));
""", "excel_r297")

    def test_pierce_uses_drag_origin_as_pivot_and_manual_mode_keeps_order(self):
        self.run_js(self.gestures + """
state.selectedActionCode = "pierce";
const render = () => { get('complete-targeting').disabled=!canCompleteTargetSelection(); renderSelectionTools(); };
bindSelectionTools(render);
render();
const marks = () => get('selection-marks').children.map(m=>m.dataset);
send("pointerdown",6,4);
send("pointermove",7,4);
const draft = marks().map(m=>m.line);
assert.deepEqual(draft.slice().sort(),["起","→"].sort());
send("pointerup",7,4);
assert.deepEqual(marks().map(m=>m.line),draft);
assert(canCompleteTargetSelection());
assert(undoSelectionStep());
get('selection-mode').onclick();
send("pointerdown",6,4);
send("pointerup",7,4);
assert.deepEqual(marks().map(m=>m.trail),["1","2终"]);
assert(undoSelectionStep());
assert(!canCompleteTargetSelection());
assert(marks().some(m=>m.nextStep==="→"));
""", "excel_r297")

    def test_grabbed_range_survives_refresh_invalid_release_and_undo(self):
        self.run_js(self.gestures + """
state.selectedActionCode = "missile";
bindSelectionTools(renderSelectionTools);
renderSelectionTools();
const original = [p(5,4),p(5,5),p(6,4),p(6,5)];
send('pointerdown',5,4);
send('pointerup',6,5);
assert.deepEqual(stagedPatternCells(),original);
send('pointerdown',5,4);
send('pointermove',5,3);
renderSelectionTools();
assert.deepEqual(stagedPatternCells(),original);
assert(undoSelectionStep());
send('pointerup',5,3);
assert.deepEqual(stagedPatternCells(),original);
send('pointerdown',5,4);
send('pointerup',9,9);
assert.deepEqual(stagedPatternCells(),original);
send('pointerdown',5,4);
send('pointermove',5,3);
renderSelectionTools();
send('pointerup',5,3);
assert.deepEqual(stagedPatternCells(),[p(5,3),p(5,4),p(6,3),p(6,4)]);
assert(canCompleteTargetSelection());
assert(undoSelectionStep());
assert.deepEqual(stagedPatternCells(),[]);
assert(!undoSelectionStep());
""", "jade")

    def test_toolbar_stays_in_the_visible_stage_and_does_not_cover_its_anchor(self):
        self.run_js("""
for(const [width,height] of [[320,456],[378,635],[1040,600]]){
  const view={left:8,right:8+width,top:104,bottom:104+height};
  for(const x of [8, width/2, width-36])for(const y of [104, 104+height/2, 104+height-44]){
    const anchor={left:x,right:x+44,top:y,bottom:y+44};
    const {left,top}=selectionPosition(view,anchor,263,54,[{rect:anchor,strong:true}]);
    assert(left>=view.left && top>=view.top && left+263<=view.right && top+54<=view.bottom);
    assert(left>=anchor.right||left+263<=anchor.left||top>=anchor.bottom||top+54<=anchor.top);
  }
}
""")
