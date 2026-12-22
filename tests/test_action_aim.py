"""Action hover must leave real targeting and the submission payload alone."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class ActionAimTests(unittest.TestCase):
    def check_js(self, script):
        setup = """
import assert from 'node:assert/strict';
import {state} from './static/core/state.js';
import {actionAim, wheelAvoidCells} from './static/tactical/action-aim.js';
import {enemyRange} from './static/tactical/move-reach.js';
import {currentPreview} from './static/tactical/targeting.js';
import {actionHintPosition, actionWheelPosition} from './static/tactical/action-readability.js';
const p = (x,y) => ({x,y});
const unit = (id,x,y,team=2) => ({
  id, player_id:team, position:p(x,y), statuses:[], stats:{attack_range:2}
});
const actor = unit('a',2,2,1);
const enemy = unit('b',6,2);
const hidden = {...unit('h',0,6),statuses:[{name:'隐身'}]};
const move = {code:'move', kind:'move', preview:{cells:[p(3,2),p(4,2)],
  selection:{mode:'move_path',max_steps:2}}};
state.selectedUnitId = actor.id;
state.screen = 'battle';
state.room = {viewer_team_id:1,viewer_player_id:1};
state.battle = {board:{width:10,height:9},units:[actor,enemy,hidden]};
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input=setup + script, capture_output=True, text=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_landing_preview_does_not_change_step_selection(self):
        self.check_js("""
state.hoveredActionCode = 'move';
const before = JSON.stringify(state);
const aim = actionAim(move, actor);
assert.deepEqual([...aim.cells], ['3,2','4,2']);
assert.deepEqual([...aim.risks], ['4,2']);
assert.equal(currentPreview().cellKeys.size, 0);
assert.equal(JSON.stringify(state), before);
state.selectedActionCode = 'move';
assert(!currentPreview(move).cellKeys.has('4,2'));
state.stagedPayload = {path:[p(3,2)]};
assert.equal(actionAim(move, actor), null);
assert.deepEqual(state.stagedPayload.path, [p(3,2)]);
state.selectedActionCode = '';
state.aiPreview = {actor_id:actor.id};
assert.equal(actionAim(move, actor), null);
""")

    def test_large_unit_uses_visible_reference_cell(self):
        self.check_js("""
actor.occupied_cells = [p(2,2),p(2,3),p(2,4)];
const aim = actionAim(move, actor);
assert.deepEqual([...aim.cells], ['3,3','4,3']);
assert.deepEqual(aim.cells, wheelAvoidCells([move],actor));
assert.deepEqual([...aim.risks], ['4,3']);
assert.deepEqual(move.preview.cells, [p(3,2),p(4,2)]);
""")

    def test_wheel_does_not_reserve_unselected_ranges_after_moving(self):
        self.check_js("""
const patterns = Array.from({length:14},(_,i) => [0,1,2].map(d=>p(i%7,3*Math.floor(i/7)+d)));
const skill = {kind:'skill',code:'large_pierce',preview:{
  cells:patterns.flat(), selection:{mode:'pattern_cells',patterns,ordered:false}}};
const attack = {kind:'attack',code:'attack',preview:{cells:[p(3,2)]}};
assert.deepEqual(wheelAvoidCells([move,skill,attack],actor), new Set(['3,2','4,2']));
assert.equal(wheelAvoidCells([{...move,available:false},skill,attack],actor).size,0);
assert.equal(wheelAvoidCells([skill,attack],actor).size,0);
assert.equal(actionAim(skill,actor).cells.size,42);
""")

    def test_precise_attack_cell_and_deferred_choices(self):
        self.check_js("""
enemy.occupied_cells = [p(6,2),p(6,3)];
const attack = {kind:'attack',code:'attack',preview:{
  target_unit_ids:['b','h'],cells:[p(6,3),p(0,6)]}};
const aim = actionAim(attack,actor);
assert.deepEqual([...aim.cells],['6,3']);
assert.equal(aim.hint,'可选 1 个目标');
assert.equal(actionAim({...attack,available:false},actor),null);
const skill = {kind:'skill',target_mode:'cell',preview:{cells:[p(8,8),p(8,7)]}};
assert.deepEqual([...actionAim(skill,actor).cells],['8,8','8,7']);
skill.preview.requires_target = false;
assert.equal(actionAim(skill,actor).tone,'effect');
skill.preview.selection = {mode:'direction_only'};
assert.equal(actionAim(skill,actor),null);
skill.preview.selection.directions = [{dx:1,dy:0}];
assert.match(actionAim(skill,actor).hint,/方向/);
attack.preview.selection = {mode:'choice_pattern',choices:[{code:'right'}]};
assert.deepEqual([...actionAim(attack,actor).cells],['6,3']);
""")

    def test_enemy_range_excludes_hidden_allies_and_cannon_dead_zone(self):
        self.check_js("""
const area = enemyRange(1);
assert(area.has('4,2') && area.has('8,4'));
assert(!area.has('6,2') && !area.has('4,3') && !area.has('1,2') && !area.has('0,7'));
enemy.siege_family = 'cannon';
const cannon = enemyRange(1);
assert(!cannon.has('6,3') && cannon.has('4,3'));
enemy.cannot_attack = true;
assert.equal(enemyRange(1).size,0);
hidden.stealth_revealed = true;
assert(enemyRange(1).has('0,7'));
assert.equal(enemyRange(null).size,0);
""")

    def test_buttons_and_explanation_can_avoid_highlights(self):
        self.check_js("""
const stage = {left:0,top:0,right:1100,bottom:620,width:1100,height:620};
const actorBox = {left:500,top:280,right:560,bottom:340};
const marks = [{left:360,top:140,right:710,bottom:480}];
const wheel = actionWheelPosition(stage,actorBox,stage,[actorBox],180,200,8,marks);
assert.equal(wheel.overlap,0);
const anchor = {...wheel,right:wheel.left+180,bottom:wheel.top+200};
const card = actionHintPosition(stage,anchor,[anchor],marks,230,120);
assert(card.left >= 7 && card.top >= 7 && card.left+230 <= 1093 && card.top+120 <= 613);
for (const box of [...marks,anchor]) {
  assert(card.left >= box.right || card.left+230 <= box.left
    || card.top >= box.bottom || card.top+120 <= box.top);
}
""")
