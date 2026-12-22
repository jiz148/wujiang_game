"""Run the response coach against the public snapshots of the scripted lessons."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

if __package__:
    from . import test_tutorial_lessons as lessons
else:
    import test_tutorial_lessons as lessons


def chain_scenes():
    scenes = []
    game = lessons.TutorialLessonTests()
    for lesson in ("first_duel", "defense", "support", "grow"):
        game.start(lesson)
        for _ in range(12):
            snapshot = game.room.serialize_state(game.token)
            tutorial = snapshot["room"]["tutorial"]
            if tutorial["completed_at"]:
                break
            battle = snapshot["battle"]
            if battle["pending_chain"]:
                scenes.append(dict(lesson=tutorial, solution=lessons.next_action(snapshot),
                                   battle={k: battle[k] for k in ("units", "pending_chain", "active_units")}))
            game.play_step()
    return scenes


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class LessonChainTests(unittest.TestCase):
    def test_next_click_uses_live_selection(self):
        script = r"""
import assert from "node:assert/strict";
import {state} from "./static/core/state.js";
import {chainCoach} from "./static/tactical/lesson-chain.js";

function button(label) {
  return {textContent:label, getClientRects() { return this.hidden ? [] : [{}]; }};
}
assert.equal(scenes.length, 7);
for (const {lesson, battle, solution} of scenes) {
  const id = lesson.step_id;
  const reactor = battle.pending_chain.current_unit_id;
  const actions = battle.active_units.find(u => u.unit_id === reactor).reactions.actions;
  const act = actions.find(a => a.action_code === solution.action_code);
  const skill = button(act.action_name);
  const back = button("返回连锁");
  back.hidden = true;
  const panel = Object.assign(button("连锁"), {
    classList:{contains:() => false},
    querySelector:selector => ({
      ".cr-back":back,
      [`.cr-pick[data-reaction="${act.action_code}"]`]:skill
    })[selector]
  });
  const confirm = button("确认" + act.action_name);
  const skip = button("本次不响应");
  const cells = new Map();
  const cell = ({x,y}) => `#board .cell[data-x="${x}"][data-y="${y}"]`;
  for (const p of [...battle.units.map(u => u.position), ...act.preview.cells]) {
    cells.set(cell(p), button(cell(p)));
  }
  const at = uid => cells.get(cell(battle.units.find(u => u.id === uid).position));
  globalThis.document = {
    getElementById:key => ({"chain-response":panel, "chain-confirm":confirm, "skip-chain":skip})[key],
    querySelector:key => cells.get(key)
  };
  Object.assign(state, {battle, selectedActionCode:"", stagedPayload:null});
  function check(target) {
    const before = JSON.stringify(state);
    const tip = chainCoach(lesson);
    assert.equal(JSON.stringify(state), before);
    assert.ok(tip?.look && tip.click && target, id);
    assert.equal(tip.targets.length, 1, id);
    assert.equal(tip.targets[0], target, id);
    return tip;
  }
  assert.equal(chainCoach({...lesson, step_id:"move"}), null);
  back.hidden = false;
  check(back);
  back.hidden = true;
  assert.equal(check(skill).click.includes("本次不响应"), id === "reaction");
  if (id === "repel") {
    state.selectedActionCode = "block";
    check(skill);
  }
  state.selectedActionCode = act.action_code;
  if (act.action_code === "light_wall") {
    const [first, second] = solution.target_unit_ids;
    check(at(first));
    if (second) {
      state.stagedPayload = {targetUnitIds:[first]};
      check(at(second));
      state.stagedPayload = {targetUnitIds:[second]};
      check(at(first));
    }
    state.stagedPayload = {targetUnitIds:solution.target_unit_ids};
  }
  if (id === "dodge") {
    check(cells.get(cell(solution)));
    state.stagedPayload = {chainTarget:{x:5,y:4}};
    assert.match(check(cells.get(cell(solution))).look, /仍在/);
    for (const dest of act.preview.outside_cells) {
      state.stagedPayload = {chainTarget:dest};
      check(confirm);
    }
  }
  assert.ok(check(confirm).click.includes(confirm.textContent));
  confirm.disabled = true;
  assert.equal(chainCoach(lesson), null);
}
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-"], input="const scenes=" + json.dumps(chain_scenes()) + ";\n" + script,
            cwd=Path(__file__).resolve().parents[1], encoding="utf-8", capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
