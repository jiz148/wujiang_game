"""Direction inputs use screen coordinates and preserve the engine's choices."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle


@unittest.skipUnless(shutil.which("node"), "Node.js required for player controls")
class DirectionPickerTests(unittest.TestCase):
    def check_js(self, body, data=None):
        script = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {state} from './static/core/state.js';
import {compass, choiceHeading, vectorHeading} from './static/tactical/compass.js';
import {displayActions} from './static/tactical/vfx.js';
import {canCompleteTargetSelection, currentPreview, cellDirectionOptions,
  setStagedCellDirectionCell, setStagedCellDirection, setStagedCellDirectionCode,
  selectGrowthCell, stagedOptionCode} from './static/tactical/targeting.js';
const data = JSON.parse(readFileSync(0, 'utf8'));
const actor = {id:'rock', player_id:1, position:{x:3, y:3}};
const action = {kind:'skill', code:'test', timing:'active', available:true};
state.screen = 'battle';
state.room = {viewer_player_id:1};
state.battle = {board:{width:10, height:10}, units:[actor],
  active_units:[{unit_id:actor.id, actions:{actions:[action]}}]};
state.selectedUnitId = actor.id;
state.selectedActionCode = action.code;
""" + body
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=ROOT,
            input=json.dumps(data), capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_pad_follows_the_pick_and_shares_reserved_cells_with_confirm(self):
        self.check_js("""
import {placeBoardPanel, panelMarks} from './static/tactical/board-panel.js';
import {selectionPosition} from './static/tactical/selection-tools.js';
const stage = {left:75, top:40, width:1300, height:740, right:1375, bottom:780};
const dock = {classList:{contains:()=>true}, getBoundingClientRect:()=>({
  left:1025, top:40, width:350, height:740
})};
globalThis.document = {
  getElementById:id => id === 'board-stage' ? {getBoundingClientRect:()=>stage} : dock,
  querySelectorAll:()=>[]
};
const cells = Array.from({length:100}, (_,i)=>{
  const x=i%10, y=Math.floor(i/10), left=stage.left+x*70+16, top=stage.top+y*70+10;
  return {dataset:{x:String(x), y:String(y)}, matches:()=>false,
    getBoundingClientRect:()=>({left,top,right:left+60,bottom:top+60})};
});
const board = {children:cells,querySelectorAll:()=>[]};
const panel = {classList:{contains:()=>false,toggle(){}},style:{setProperty(){}},
  offsetWidth:206,offsetHeight:276};
const clear = (a,b) => a.left>=b.right || a.right<=b.left || a.top>=b.bottom || a.bottom<=b.top;
function place(cell, reserved=[]) {
  placeBoardPanel(panel,board,cell,reserved);
  const left = stage.left+parseFloat(panel.style.left), top = stage.top+parseFloat(panel.style.top);
  const box = {left,top,right:left+panel.offsetWidth,bottom:top+panel.offsetHeight};
  assert.ok(left>=stage.left && top>=stage.top && box.right<=1025 && box.bottom<=stage.bottom);
  assert.ok(clear(box,cell.getBoundingClientRect()));
  return box;
}
// The target is four squares to the right. Its pad should follow it.
for (const cell of [cells[42],cells[46]]) {
  const pad=place(cell), target=cell.getBoundingClientRect();
  assert.ok(Math.abs(pad.left-target.right)<25 || Math.abs(pad.right-target.left)<25);
}
const area = Array.from({length:25},(_,i)=>({x:4+i%5,y:2+Math.floor(i/5)}));
const pad=place(cells[46],area);
assert.deepEqual(place(cells[46],area.reverse()),pad);
const marks=panelMarks(panel);
assert.equal(marks.length,25);
assert.ok(marks.every(({rect})=>clear(pad,rect)));
const tools=selectionPosition({...stage,right:1025},pad,228,68,[{rect:pad,strong:true},...marks],7,null,true);
const bar={...tools,right:tools.left+228,bottom:tools.top+68};
assert.ok(clear(bar,pad) && marks.every(({rect})=>clear(bar,rect)));
""")

    def test_headings_preserve_shot_counts_prompt_tokens_and_absolute_cells(self):
        self.check_js("""
assert.deepEqual(compass.map(d => d?.name || ''),
  ['左上','上','右上','左','','右','左下','下','右下']);
for (const d of compass.filter(Boolean)) assert.equal(vectorHeading(d.dx,d.dy), d);
assert.equal(choiceHeading({code:'0,1',label:'+0,+1'}).index,7);
assert.equal(choiceHeading({code:'up_left',label:'左上'}).index,0);
assert.equal(choiceHeading({code:'1,0,3',label:'方向 +1,+0，3 发'}).shots,'3');
assert.equal(choiceHeading({code:'1,0',label:'1,0'}),null);
assert.equal(choiceHeading({code:'1,0',label:'左上 (1,0)'}),null);
state.battle.pending_damage_choice = {kind:'required_direction', options:['+1,+0','0,-1','→(1,0)']};
const options = displayActions();
assert.deepEqual(options.map(a => a.target_unit_id),['+1,+0','0,-1','→(1,0)']);
assert.deepEqual(options.map(a => a.heading?.name),['右','上',undefined]);
state.battle.pending_damage_choice = {kind:'required_option_selection',options:['token','0,1'],
  choice_context:{option_labels:{token:'方向 0,1'}}};
assert.equal(displayActions()[0].heading.name,'下');
assert.equal(displayActions()[0].target_unit_id,'token');
assert.equal(displayActions()[1].heading,null);
""")

    def test_tidal_preview_matches_engine_interior_and_clipped_landings(self):
        battle = create_battle("excel_r354", "excel_r031")
        actor = next(u for u in battle.player_units(1) if u.hero_code == "excel_r354")
        actor.position = Position(2, 2)
        skill = actor.get_skill("amethyst_tidal_fist")
        preview = skill.preview(battle, actor)
        self.assertNotIn("direction_offsets", preview)
        cases = []
        for cell in (Position(4, 2), Position(0, 0), Position(1, 0)):
            self.assertIn(cell.to_dict(), preview["cells"])
            for direction in preview["selection"]["directions"]:
                payload = dict(cell.to_dict(), direction=direction)
                if skill.can_use(battle, actor, payload)[0]:
                    hit = skill.get_target_cells_for_payload(battle, actor, payload)
                    cases.append([cell.to_dict(), direction, [f"{p.x},{p.y}" for p in hit]])
                else:
                    cases.append([cell.to_dict(), direction, []])
        self.check_js("""
actor.skills = [data.skill];
state.battle.board = data.board;
action.preview = data.preview;
action.code = state.selectedActionCode = data.skill.code;
for (const [cell,direction,keys] of data.cases) {
  setStagedCellDirectionCell(cell);
  setStagedCellDirection(direction);
  assert.equal(canCompleteTargetSelection(),keys.length > 0);
  assert.deepEqual(currentPreview().destinationCellKeys,new Set(keys));
}
setStagedCellDirectionCell({x:4,y:2});
setStagedCellDirection({dx:-1,dy:0});
setStagedCellDirectionCell({x:0,y:0});
assert.equal(state.stagedPayload.direction,undefined);
assert.equal(canCompleteTargetSelection(),false);
""", {"skill": skill.to_public_dict(battle), "preview": preview, "cases": cases,
      "board": {"width": battle.width, "height": battle.height}})

    def test_restricted_landings_keep_payment_and_clear_invalid_choice(self):
        self.check_js("""
const [a,b] = [{x:0,y:0},{x:1,y:0}];
const directions = [{code:'down',label:'下'},{code:'right',label:'右'}];
action.preview = {requires_target:true, cells:[a,b], payment_options:[{code:'free'},{code:'paid'}],
  selection:{mode:'cell_direction',directions},
  direction_destinations:[{landing:a,choice_code:'right',destination_cells:[b]},
    {landing:b,choice_code:'down',destination_cells:[{x:1,y:1}]}]};
state.stagedPayload = {paymentCode:'paid'};
setStagedCellDirectionCell(a);
assert.deepEqual(cellDirectionOptions(action,a),[directions[1]]);
setStagedCellDirectionCode('right');
assert.equal(canCompleteTargetSelection(),true);
setStagedCellDirectionCell(b);
assert.deepEqual(state.stagedPayload,{paymentCode:'paid',cell:b});
assert.equal(canCompleteTargetSelection(),false);
action.preview = {cells:[a,b],selection:{mode:'cell_direction',
  directions_by_cell:{'0,0':[{dx:1,dy:0}],'1,0':[{dx:0,dy:1}]}}};
assert.deepEqual(cellDirectionOptions(action,b),[{dx:0,dy:1}]);
""")

    def test_rock_growth_again_from_every_anchor_and_at_board_edge(self):
        battle = create_battle("excel_r045", "excel_r031")
        actor = next(u for u in battle.player_units(1) if u.hero_code == "excel_r045")
        actor.position = Position(3, 3)
        skill = actor.get_skill("rock_grow")
        first = skill.preview(battle, actor)
        cases = []
        for cells in skill.options(battle, actor).values():
            actor.set_footprint_cells(cells)
            cases.append({"body": [p.to_dict() for p in cells], "preview": skill.preview(battle, actor)})
        actor.position = Position(0, 0)
        actor.set_footprint_cells([actor.position])
        self.check_js("""
action.preview = data.first;
const first = currentPreview().growth;
assert.equal(selectGrowthCell(first,'3,2'),true);
assert.equal(canCompleteTargetSelection(),false);
assert.deepEqual(currentPreview().growth.tied.map(c=>c.code),['nw','ne']);
assert.equal(selectGrowthCell(first,'4,2'),true);
assert.equal(stagedOptionCode(),'ne');
assert.equal(currentPreview().growth.tied.length,0);
for (const {body,preview} of data.cases) {
  actor.occupied_cells = body;
  action.preview = preview;
  const {growth} = currentPreview();
  assert.equal(growth.choices.length,4);
  for (const {code,corner,heading,added} of growth.choices) {
    assert.equal(added.length,5);
    assert.equal(selectGrowthCell(growth,[corner.x,corner.y].join(',')),true);
    assert.equal(stagedOptionCode(),code);
    assert.equal(canCompleteTargetSelection(),true);
    assert.equal(selectGrowthCell(growth,[corner.x-heading.dx,corner.y-heading.dy].join(',')),true);
    assert.equal(stagedOptionCode(),code);
  }
}
actor.position = {x:0,y:0};
actor.occupied_cells = [actor.position];
action.preview = data.edge;
const edge = currentPreview().growth;
assert.deepEqual(edge.choices.map(c=>c.code),['se']);
assert.equal(selectGrowthCell(edge,'-1,-1'),false);
assert.equal(selectGrowthCell(edge,'1,1'),true);
assert.equal(stagedOptionCode(),'se');
""", {"first": first, "cases": cases, "edge": skill.preview(battle, actor)})

class RockGrowthTests(unittest.TestCase):
    def test_second_growth_keeps_previous_body_and_uses_new_direction(self):
        battle = create_battle("excel_r045", "excel_r031")
        actor, enemy = [next(u for u in battle.player_units(team) if not u.is_summon)
                        for team in (1, 2)]
        actor.position, enemy.position = Position(3, 3), Position(7, 7)
        battle.configure_turn_order([actor.unit_id, enemy.unit_id])
        battle.start_current_turn()
        actor.mana_points = 4
        for code, size in (("se", 2), ("nw", 3)):
            if size == 3:
                for _ in range(2):
                    battle.perform_action({"type": "end_turn"})
            skill = actor.get_skill("rock_grow")
            previous = set(battle.unit_cells(actor))
            added = skill.preview(battle, actor)["selection"]["cells_by_option"][code]
            battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                   "skill_code": "rock_grow", "option_code": code})
            for _ in range(8):
                if not battle.pending_chain:
                    break
                battle.perform_action({"type": "chain_skip"})
            self.assertIsNone(battle.pending_chain)
            self.assertEqual(set(battle.unit_cells(actor)), previous | {Position(**p) for p in added})
            self.assertEqual(actor.footprint_width, size)
            self.assertFalse(skill.can_use(battle, actor)[0])
        self.assertEqual(actor.mana_points, 0)
