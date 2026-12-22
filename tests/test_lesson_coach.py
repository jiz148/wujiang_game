"""Check the read-only prompts against the same public lessons the UI uses."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

if __package__:
    from . import test_tutorial_lessons as lessons
else:
    import test_tutorial_lessons as lessons


def public_steps():
    game = lessons.TutorialLessonTests()
    for name in lessons.LESSONS:
        game.start(name)
        for _ in range(15):
            snapshot = game.room.serialize_state(game.token)
            tutorial = snapshot["room"]["tutorial"]
            if tutorial["completed_at"]:
                break
            battle = snapshot["battle"]
            if not battle["pending_chain"]:  # see test_lesson_chain.py for responses
                action = lessons.next_action(snapshot)
                actor = action.get("unit_id", battle["active_turn_unit_id"])
                yield dict(lesson=tutorial, actor=actor, action=action,
                           battle={k: battle[k] for k in ("units", "active_units")})
            game.play_step()
        else:
            raise AssertionError(name)


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class LessonCoachTests(unittest.TestCase):
    def test_spotlight_stays_next_to_the_highlight_when_a_strip_is_in_the_way(self):
        script = r"""
import assert from "node:assert/strict";
import {lessonPlacement} from "./static/tactical/lesson-spotlight.js";
const rect = (left,top,w,h) => ({left,top,w,h,right:left+w,bottom:top+h,x:left+w/2,y:top+h/2});
for (const width of [820,1280,1920,2560]) {
  const height=780;
  const rail=rect(width-434,178,418,587);
  const tabs=rect(rail.left,178,57,587);
  const focus=rect(width-342,343,300,20);
  const skill=rect(width-351,312,315,107);
  const avoid=[focus,skill,tabs,rect(0,0,width,178),rect(width-318,190,309,41)];
  const {best,placement}=lessonPlacement(focus,218,119,avoid,{width,height,rail});
  assert.equal(best.turn,90);
  assert.equal(best.y,focus.y);
  assert.equal(placement.left+218,rail.left-10);
  assert.equal(placement.top+119/2,focus.y);
  // With no dock, the nearest empty space is immediately below the skill.
  const fallback=lessonPlacement(focus,218,119,avoid,{width,height}).placement;
  assert.equal(fallback.left+109,focus.x);
  assert.equal(fallback.top,skill.bottom+10);
  // When the rows below are also occupied, use the strip's near edge.
  avoid.push(rect(tabs.left,skill.bottom,width-tabs.left,height-skill.bottom));
  const side=lessonPlacement(focus,218,119,avoid,{width,height}).placement;
  assert.equal(side.left+218,tabs.left-10);
}
// A bottom drawer leaves only a shallow band between guide and close button.
const focus=rect(37,495,307,20);
const avoid=[focus,rect(0,0,375,207),rect(14,286,347,36),rect(0,328,375,340)];
const view={width:375,height:667,rail:rect(5,279,365,388)};
assert.ok(!lessonPlacement(focus,218,127,avoid,view).placement);
const compact=lessonPlacement(focus,359,59,avoid,view).placement;
assert.ok(compact.top>207 && compact.top+59<286);
assert.equal(compact.left,8);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input=script, encoding="utf-8", capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])

    def test_only_confirmed_lesson_topics_are_skipped_per_account(self):
        script = r"""
import assert from "node:assert/strict";
import {state} from "./static/core/state.js";
import {lessonCues, acknowledgeLessonCue} from "./static/tactical/lesson-observations.js";
import {readProgress, updateProgress} from "./static/platform/academy-progress.js";
const disk = new Map();
globalThis.localStorage = {getItem:k=>disk.get(k),setItem:(k,v)=>disk.set(k,v)};
const ring={}, mana={}, count={};
globalThis.document = {
  querySelector:()=>null,
  querySelectorAll:()=>[{dataset:{unitId:"a"},querySelector:s=>s===".piece-ring"?ring:mana}],
};
const skill = {code:"remote_dragon_breath", uses_this_turn:0, max_uses_per_turn:2, mana_cost:2};
const actor = {id:"a", hp:1, max_hp:1, mana:4, max_mana:5, skills:[skill], attacks_used:0};
const button = {dataset:{actionCode:"attack"},querySelector:()=>count,matches:()=>false};
const show = (step_id,progress={}) => lessonCues({step_id},{},[button],actor,progress);
state.authUser = {user_id:1};
updateProgress(p=>{p.seen.push("basic");p.done.push("aim");p.hints=false;});
const first = show("select_unit");
assert.deepEqual(first.map(c=>c.node),[ring,mana,undefined]);
assert.deepEqual(show("select_unit"),first);
acknowledgeLessonCue(first[0].topic);
assert.deepEqual(show("select_unit"),first.slice(1));
const attack = show("basic_attack")[0];
acknowledgeLessonCue(attack.topic);
acknowledgeLessonCue(attack.topic);
assert.deepEqual(show("first_strike"),[{}]);
assert.deepEqual(readProgress(),{seen:["basic","lesson:health-ring","lesson:attack-count"],done:["aim"],hints:false});
button.dataset.actionCode="move";
assert.equal(show("move")[0].node,count);
button.dataset.actionCode="attack";
state.authUser = {user_id:2};
assert.deepEqual(show("basic_attack")[0],attack);
state.authUser = {user_id:1};
const progress={};
button.dataset.actionCode=skill.code;
acknowledgeLessonCue(show("combo",progress)[0].topic);
skill.uses_this_turn=1;actor.mana=2;
const spent = show("combo",progress);
assert.deepEqual(spent.map(c=>c.node),[mana,undefined]);
acknowledgeLessonCue(spent[0].topic);
skill.uses_this_turn=2;actor.mana=0;
button.dataset.actionCode="attack";
const exhausted=show("combo",progress);
assert.match(exhausted[0].text,/剩 0 次/);
assert.equal(exhausted.length,2);
button.dataset.actionCode="";
state.selectedActionCode="attack";
acknowledgeLessonCue(show("basic_attack")[0].topic);
assert.deepEqual(show("basic_attack"),[{}]);
assert.match(show("combo")[0].title,/守 4/);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input=script, encoding="utf-8", capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])

    def test_lesson_hand_follows_public_totals_and_real_damage(self):
        script = r"""
import assert from "node:assert/strict";
import {state} from "./static/core/state.js";
import {lessonCues} from "./static/tactical/lesson-observations.js";
const hp = {}, mp = {}, remaining = {};
function piece(unitId) {
  return {dataset:{unitId}, querySelector:s=>s===".piece-ring"?hp:mp};
}
globalThis.document = {querySelector:()=>null, querySelectorAll:()=>[piece("a"),piece("b")]};
const action = {dataset:{actionCode:"remote_dragon_breath"}, querySelector:()=>remaining};
const skill = {code:"remote_dragon_breath", uses_this_turn:0, max_uses_per_turn:2, mana_cost:2};
const actor = {id:"a",player_id:1,hp:1,max_hp:1,mana:5,max_mana:5,skills:[skill],attacks_used:0,stats:{attack:3}};
const enemy = {id:"b",player_id:2,hp:0.5,stats:{defense:3}};
state.battle = {units:[actor,enemy],damage_rule:"summary"};
const progress = {};
const show = step_id=>lessonCues({step_id},{},[action],actor,progress);
// Keep both the number and original wording in the spotlight.
const trait = {dataset:{traitNumber:"6"}, closest:s=>s==="#selected-card",querySelector:()=>({})};
assert.equal(lessonCues({step_id:"first_strike"},{read:trait},[action],actor,progress)[0].node,trait);
assert.deepEqual(show("select_unit").map(c=>c.node),[hp,mp,undefined]);
const damage = show("end_turn")[0].compare;
assert.deepEqual(damage.map(r=>r.amount),[1,0.5,0.25]);
assert.equal(damage.find(r=>r.current).amount,0.5);
assert.match(show("finish")[0].text,/挡住/);
actor.hp=0.5;
assert.match(show("finish")[0].text,/没有用光墙/);
actor.mana=4;
assert.match(show("combo")[0].title,/2 \/ 2/);
skill.uses_this_turn=1;
actor.mana=2;
const after=show("combo");
assert.equal(after[0].node,mp);
assert.match(after[0].title,/4 → 2/);
assert.equal(after[1].node,remaining);
assert.match(after[1].title,/1 \/ 2/);
assert.deepEqual(show("combo"),after);
skill.uses_this_turn=2;
actor.mana=0;
action.dataset.actionCode="attack";
assert.match(show("combo")[0].title,/2 → 0/);
assert.match(show("combo")[0].text,/剩 0 次/);
assert.equal(show("combo")[1].node,remaining);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input=script, encoding="utf-8", capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])

    def test_local_selection_updates_the_guide_without_a_server_step(self):
        script = r"""
import assert from "node:assert/strict";
import {state} from "./static/core/state.js";
import {renderLessonCoach} from "./static/tactical/lesson-coach.js";

const control = textContent => ({
  textContent, dataset:{}, getClientRects:()=>[{}], closest:()=>null,
});
const look = control(""), click = control("");
const goal = control(""), confirm = control("确认移动"), undo = control("撤回"), east = control("东");
const coach = {querySelector: s => s.includes("look") ? look : click};
const hosts = new Map([
  ["#lesson-guide .lesson-coach", coach],
  ['#board .cell[data-x="4"][data-y="3"]', goal],
  ['#board-alert [data-pattern-choice="east"]', east],
]);
globalThis.document = {
  addEventListener() {}, removeEventListener() {},
  querySelector: s => hosts.get(s),
  querySelectorAll: s => s.includes("#complete-targeting") ? [confirm]
    : s.includes("#selection-undo") ? [undo] : [],
};
const lesson = {lesson_id:"first_duel", step_id:"move",
  step:{id:"move", instruction:"", allowed:["move"], cell:{x:4,y:3}}};
state.room = {tutorial:lesson};
state.battle = {units:[{id:"actor", position:{x:2,y:3}}]};
state.selectedUnitId = "actor";
state.selectedActionCode = "move";
function check(draft, el) {
  state.stagedPayload = draft;
  renderLessonCoach(lesson);
  assert.equal(el.dataset.lessonFocus, "click", click.textContent);
}
confirm.disabled = true;
check(null,goal);
confirm.disabled = false;
check({path:[{x:3,y:3}]}, undo);
assert.match(look.textContent,/终点/);
assert.equal(goal.dataset.lessonFocus,undefined);
check({path:[{x:3,y:3},{x:4,y:3}]},confirm);
assert.equal(undo.dataset.lessonFocus,undefined);
lesson.step_id = lesson.step.id = "spend";
lesson.step.allowed = ["deadly_bow"];
state.selectedActionCode = "deadly_bow";
confirm.disabled = true;
check(null,east);
check({choiceCode:"east"},goal);
assert.equal(east.dataset.lessonFocus,undefined);
renderLessonCoach(null);
assert.equal(goal.dataset.lessonFocus,undefined);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input=script, encoding="utf-8", capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])

    def test_guide_covers_real_lesson_actions(self):
        script = r"""
import assert from "node:assert/strict";
import {state} from "./static/core/state.js";
import {basicCoach, coverageHint} from "./static/tactical/lesson-prompts.js";
import {advancedCoach} from "./static/tactical/lesson-advanced.js";

const seen = new Set();
for (const {lesson, battle, actor, action} of scenes) {
  const id = lesson.step_id;
  seen.add(lesson.lesson_id);
  const unit = battle.units.find(u => u.id === actor);
  Object.assign(state, {battle, selectedUnitId:actor, selectedActionCode:"", stagedPayload:null});
  const before = JSON.stringify(battle);
  const tip = basicCoach(lesson, unit, "") || advancedCoach(lesson);
  assert.ok(tip?.look, id);
  if (id === "select_unit") assert.deepEqual(tip.cells, [unit.position]);
  else assert.ok(lesson.step.allowed.includes(tip.code), id + " / " + tip.code);
  if (id === "combo") {
    const breath = unit.skills.find(s => s.code === "remote_dragon_breath");
    assert.equal(tip.code, breath.uses_this_turn < breath.max_uses_per_turn ? "remote_dragon_breath" : "attack");
    const spent = {...unit, mana:0,attacks_used:0, skills:[{...breath,uses_this_turn:2}]};
    assert.equal(basicCoach(lesson, spent, "").code,"attack");
    assert.match(basicCoach(lesson, spent, "").look,/0 魔/);
    const magic = basicCoach(lesson, unit, "remote_dragon_breath");
    assert.equal(magic.cells.length, 2);
    assert.equal(basicCoach(lesson, unit, "attack").cells.length, 1);
  }
  if (action.type === "move" && !["large_move","dismount"].includes(id)) {
    assert.equal(tip.code, "move", id);
    assert.deepEqual(tip.cells, [{x:action.x, y:action.y}], id);
  }
  if (action.cells) assert.equal(coverageHint(id, action.cells), "", id);
  if (id === "split") {
    assert.equal(tip.cells.length, 3);
    state.selectedActionCode = tip.code;
    state.stagedPayload = {cells:tip.cells.slice(0,2)};
    const next = advancedCoach(lesson);
    assert.deepEqual(next.cells, [tip.cells[2]]);
    assert.match(next.aim, /1 个/);
  }
  if (id === "summon_three" || id === "summon_paid") {
    assert.equal(tip.cells.length, 1);
    const p = tip.cells[0];
    const source = battle.active_units.find(u => u.unit_id === actor);
    const skill = source.actions.actions.find(a => a.code === tip.code);
    assert.ok(skill.preview.cells.some(c => c.x === p.x && c.y === p.y));
  }
  assert.equal(JSON.stringify(battle), before);
}
assert.equal(seen.size, 21);
assert.match(coverageHint("area",[{x:5,y:4},{x:6,y:4},{x:5,y:5},{x:6,y:5}]), /误伤/);
assert.match(coverageHint("area",[{x:5,y:4}]), /吟游诗人/);
assert.match(coverageHint("pierce",[{x:7,y:4},{x:7,y:5}]), /同一排/);
assert.match(coverageHint("test_magic",[{x:5,y:4}]), /同时/);
assert.match(coverageHint("many_cells",[{x:4,y:4}]), /身体外/);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input="const scenes=" + json.dumps(list(public_steps())) + ";\n" + script,
            encoding="utf-8", capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
