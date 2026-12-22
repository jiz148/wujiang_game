"""Use actual public battle snapshots, including steps that replace the board."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

if __package__:
    from . import test_tutorial_lessons as lessons
else:
    import test_tutorial_lessons as lessons


def frame(game):
    public = game.room.serialize_state(game.token)
    return {"lesson": public["room"]["tutorial"], "battle": public["battle"]}


def matches():
    game = lessons.TutorialLessonTests()
    for lesson_id in lessons.LESSONS:
        game.start(lesson_id)
        frames = [frame(game)]
        for _ in range(12):
            guide = frames[-1]["lesson"]
            if guide["completed_at"]:
                break
            game.play_step()
            frames.append(frame(game))
        yield lesson_id, frames

    # Both the defensive response and the final attack are optional.
    game.start("first_duel")
    for _ in range(4):
        game.play_step()
    frames = [frame(game)]
    game.room.perform_action(game.token, {"type": "chain_skip"})
    frames.append(frame(game))
    units = frames[-1]["battle"]["units"]
    game.room.perform_action(game.token, {
        "type": "attack", "unit_id": units[0]["id"], "target_unit_id": units[1]["id"],
    })
    yield "skip", [*frames, frame(game)]

    game.start("actions")
    first = frame(game)
    breath = lessons.next_action(game.room.serialize_state(game.token))
    game.room.perform_action(game.token, breath)
    second = frame(game)
    game.room.perform_action(game.token, breath)
    third = frame(game)
    units = third["battle"]["units"]
    game.room.perform_action(game.token, {
        "type": "attack", "unit_id": units[0]["id"], "target_unit_id": units[1]["id"],
    })
    yield "attack_last", [first, second, third, frame(game)]

    game.start("graduate")
    for _ in range(3):
        game.play_step()
    frames = [frame(game)]
    game.room.perform_action(game.token, {
        "type": "skill", "skill_code": "harden", "unit_id": frames[0]["battle"]["active_turn_unit_id"],
    })
    frames.append(frame(game))
    for _ in range(2):
        game.play_step()
        frames.append(frame(game))
    yield "immune", frames

    game.start("borrow")
    game.play_step()
    first = frame(game)
    game.play_step(target_unit_id="1")
    yield "other_trait", [first, frame(game)]


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class LessonOutcomeTests(unittest.TestCase):
    def test_coach_explains_real_actions_and_ignores_duplicate_frames(self):
        script = r"""
import assert from "node:assert/strict";
import {lessonOutcome} from "./static/tactical/lesson-outcomes.js";
import {readLessonTurn} from "./static/tactical/lesson-dialogue.js";
import {lessonPreview,usefulDirection} from "./static/tactical/lesson-live.js";
import {lessonExample} from "./static/tactical/lesson-workshop.js";
import {state} from "./static/core/state.js";
import {advancedCoach} from "./static/tactical/lesson-advanced.js";
import {renderLessonCoach} from "./static/tactical/lesson-coach.js";
import {traitReadout} from "./static/tactical/trait-text.js";
const results = {};
const stories = {};
for (const [name,frames] of Object.entries(matches)) {
  const original = JSON.stringify(frames);
  assert.ok(frames.at(-1).lesson.completed_at || name==="immune", name);
  assert.equal(readLessonTurn(null,null),null);
  stories[name] = frames.map(({lesson,battle},i) => {
    const room = {room_id:name,tutorial:lesson};
    const turn = readLessonTurn(room,battle);
    assert.equal(readLessonTurn(room,{...battle}),turn);
    assert.ok(turn.coach, name+" "+lesson.step_id);
    assert.ok(!("cadet" in turn));
    assert.doesNotMatch([turn.coach,turn.outcome,lesson.step.instruction,lesson.step.hint].join(" "), /undefined|null|NaN|学员|夜巡|巡逻队|守山口|超级信鸽|上杉|回避后重置普攻|技能后免伤|地狱再临|山岗厚重|攻一魔免|可格挡反击/);
    assert.equal(turn.outcome, i ? lessonOutcome(frames[i-1],frames[i]) : "");
    return turn;
  });
  const {lesson,battle} = frames[0];
  const retry = readLessonTurn({room_id:name,tutorial:{...lesson,retry_count:42}},battle);
  assert.equal(retry.outcome,"");
  results[name] = frames.slice(1).map((frame,i)=>{
    const before = frames[i];
    const message = lessonOutcome(before, frame);
    assert.match(message, /\*\*[^*]+\*\*/, name+" "+before.lesson.step_id);
    assert.doesNotMatch(message, /undefined|null|NaN/);
    assert.equal(lessonOutcome(frame,frame),"");
    assert.equal(lessonOutcome(before,{...frame,lesson:{...frame.lesson,retry_count:1}}),"");
    return message.replaceAll("**","");
  });
  assert.equal(JSON.stringify(frames),original);
}
assert.match(stories.actions[2].coach,/普攻用过/);
const fresh = stories.graduate.find(t=>t.lesson.step_id==="investigate");
assert.match(fresh.coach,/艾莉/);
assert.doesNotMatch(fresh.coach,/上衫/);
assert.match(fresh.outcome,/上衫/);
for (const [name, index, clue] of [["attack_last",2,/0.*魔.*普攻/],["summon",2,/免费召 1 次/]]) {
  const {lesson,battle} = matches[name][index];
  const reopened = readLessonTurn({room_id:"resumed-"+name,tutorial:lesson},battle);
  assert.equal(reopened.outcome,"");
  assert.match(reopened.coach+lessonPreview(lesson.step_id,battle.units[0],null,{},battle),clue);
}
assert.match(lessonPreview("move",{stats:{speed:3}},"move",{path:[{},{}]}), /预览.*2.*3.*确认/);
assert.match(lessonPreview("combo",{},"attack"), /点中.*不用再确认/);
assert.match(lessonPreview("area",{},"remote_dragon_breath"), /箭头.*完成选择/);
const down = {dataset:{lessonArea:'[{"x":7,"y":4},{"x":7,"y":5}]'}};
const right = {dataset:{lessonArea:'[{"x":7,"y":4},{"x":8,"y":4}]'}};
assert.equal(usefulDirection("pierce",[down,right]),right);
assert.equal(usefulDirection("pierce",[down]),undefined);
for (const [name,step,expected] of [
  ["counters","charge",/魔 4 → 4.*魔力点 4 → 5/],
  ["counters","spend",/魔 4 → 3.*魔力点 5 → 0/],
  ["summon","summon_paid",/免费召 0 次.*0\.5 魔.*5 → 4\.5/],
  ["final_round","outnumber",/30 轮末.*计数/],
  ["weather","snow_move",/5 次.*火葬者/],
]) {
  const {battle} = matches[name].find(f=>f.lesson.step_id===step);
  assert.match(lessonPreview(step,battle.units[0],null,{},battle),expected);
}
const score = lessonExample(stories.final_round.at(-1)).pages;
assert.match(score[0].lines.join(""),/超级信鸦.*报信乌鸦.*2 个.*魔战士.*1 个/);
assert.match(score.at(-1).lines.join(""),/并列第一.*随机/);
assert.match(results.mount.at(-1),/骑士.*0 次.*马.*0 次/);
assert.match(results.counters.at(-1),/5 → 0.*攻 5.*守 3.*1 血/);
assert.match(results.first_duel[4],/1 魔.*没掉/);
assert.match(results.skip[0],/没开光墙.*0.5 血/);
assert.match(results.skip[1],/普攻.*没花魔/);
assert.match(results.actions[1],/普攻.*0.25.*2 魔/);
assert.match(results.attack_last[1],/用完.*0.25.*不用魔/);
assert.match(results.attack_last[2],/普攻.*0.25/);
assert.match(results.giant[0],/4 格.*2 格.*攻 4.*守 6.*0.125/);
assert.match(results.graduate.at(-1),/免伤.*没生效/);
assert.match(results.immune.at(-1),/没掉血/);
assert.match(results.summon[0],/免费召唤 2 次/);
assert.match(results.summon[1],/免费召唤 1 次/);
assert.match(results.summon[2],/免费次数用完/);
assert.match(results.summon[3],/0.5 魔/);
// The coach, examples and spotlight must follow the printed order, including
// footprint and continuation clauses without their own battle component.
for (const [key,id,name,fragment] of [
  ["graduate","first_strike","盲人剑士","普攻被回避后攻击次数重置"],
  ["graduate","investigate","艾莉","主动技能"],
  ["stealth","detect","式","反隐"],
  ["giant","many_cells","山岗护卫","最高受到2格伤害"],
  ["revive","destroy","地狱的银角","被技能破坏"],
]) {
  const step = stories[key].find(s=>s.lesson.step_id===id);
  const unit = step.battle.units.find(u=>u.name===name);
  const number = unit.raw_trait_text.split("；").findIndex(text => text.includes(fragment)) + 1;
  const row = traitReadout(unit).rows.find(item=>item.source?.includes(fragment));
  assert.ok(row?.trait && number, name);
  assert.equal(row.number, number, name);
  assert.ok(step.coach.includes(row.label), name + " " + step.coach);
  const {lesson,battle} = step;
  Object.assign(state, {room:{tutorial:lesson}, battle, selectedUnitId:battle.active_turn_unit_id, selectedActionCode:""});
  if (["detect","many_cells","destroy"].includes(id)) assert.ok(advancedCoach(lesson).look.includes(row.label), id);
  if (["detect","many_cells"].includes(id)) assert.ok(JSON.stringify(lessonExample(step)).includes(row.label), id);

  const focus = {dataset:{}, closest:()=>null, getBoundingClientRect:()=>({top:10,bottom:30})};
  const pane = {contains:()=>true, querySelector:s=>s===`article[data-trait-number="${number}"]` ? focus : null};
  const card = {dataset:{unitId:unit.id}, getBoundingClientRect:()=>({top:0,bottom:100}),
    querySelector:s=>s==='[data-section="traits"]' ? pane : {offsetHeight:5}};
  globalThis.document = {
    addEventListener(){}, querySelectorAll:()=>[],
    querySelector(s) {
      if (s.endsWith("#selected-card")) return card;
      if (s.endsWith(".lesson-coach")) return {querySelector:()=>({})};
      return {getClientRects:()=>[]};
    },
  };
  renderLessonCoach(lesson);
  assert.equal(focus.dataset.lessonFocus,"read",id);
}
assert.match(results.borrow.at(-1),/火葬者的特性1/);
assert.match(results.other_trait[0],/火葬者的特性2/);
assert.match(results.equip.at(-1),/守从 2 升到 4/);
"""
        data = json.dumps(dict(matches()), ensure_ascii=False)
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input="const matches = " + data + ";\n" + script, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
