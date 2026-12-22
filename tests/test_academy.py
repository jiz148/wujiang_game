"""Menu, browser progress and isolation contracts for the training rooms."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import unittest

from wujiang.tactical.rooms.multiplayer import RoomError, RoomRegistry
from wujiang.tactical.rooms.tutorial_scenes import LESSONS

ROOT = Path(__file__).resolve().parents[1]


class AcademyTests(unittest.TestCase):
    def test_new_lesson_retires_only_the_previous_private_lesson_of_this_player(self):
        registry = RoomRegistry()

        def create(kind, user=10):
            room, _, _ = registry.create_room("Tester", "classic", account_user_id=user, experience_kind=kind)
            return room

        public = create("custom")
        old = create("tutorial")
        unrelated = create("tutorial", 11)
        practice = create("practice")
        lesson = create("tutorial")
        old.created_at = lesson.created_at - 1
        registry.retire_training_rooms(lesson, 10)
        with self.assertRaises(RoomError):
            registry.get_room(old.room_id)
        for room in (public, lesson, unrelated, practice):
            self.assertIs(registry.get_room(room.room_id), room)
        self.assertEqual([r["room_id"] for r in registry.list_rooms()], [public.room_id])
        with self.assertRaises(RoomError):
            lesson.join("Other", account_user_id=12)

    @unittest.skipUnless(shutil.which("node"), "requires Node")
    def test_menu_and_tips_follow_the_real_lessons_and_account(self):
        script = """
import assert from 'node:assert/strict';
import { state } from './static/core/state.js';
import { displayActions } from './static/tactical/vfx.js';
import { courses, markCompleted, readProgress, updateProgress, lessonRoomKey } from './static/platform/academy-progress.js';
import { academyRules } from './static/platform/academy-rules.js';
import { attackTip, responseTip, actionTip, unitTip } from './static/tactical/training-hints.js';

assert.deepEqual(courses.slice(0,-2).map(c=>c[0]), LESSON_IDS);
assert.deepEqual(courses.slice(-2).map(c=>c[0]), ['bp','autochess']);
assert.equal(academyRules.length,13);
assert.equal(academyRules.flatMap(g=>g.qs).length,66);
const saved = new Map();
globalThis.localStorage = {getItem:k=>saved.get(k), setItem:(k,v)=>saved.set(k,v)};
state.authUser={user_id:7};
const id=lessonRoomKey();
markCompleted('graduate');
markCompleted('graduate');
updateProgress(p=>{p.hints=false;});
state.authUser={user_id:8};
assert.notEqual(lessonRoomKey(),id);
assert.deepEqual(readProgress(),{hints:true,done:[],seen:[]});
state.authUser={user_id:7};
assert.deepEqual(readProgress(),{hints:false,done:['graduate'],seen:[]});

state.room={experience_kind:'tutorial',tutorial:{lesson_id:'support',step:{allowed:['chain_react']}}};
state.selectedUnitId='a';
state.battle={pending_chain:{},active_units:[{unit_id:'a',reactions:{actions:[
  {action_code:'light_wall',action_type:'skill',timing:'passive'}]}}]};
assert.deepEqual(displayActions().map(a=>a.code),['light_wall']);
state.room.tutorial.step.allowed.push('chain_skip');
assert.deepEqual(displayActions().map(a=>a.code),['light_wall','chain_skip']);
state.room={experience_kind:'custom'};
assert.deepEqual(displayActions().map(a=>a.code),['light_wall','chain_skip']);
assert.match(responseTip([{code:'evasion',preview:{resets_attack:true}}],{name:'盲人剑士'},[])[1],/盲人剑士.*重置/);
assert.match(attackTip({performed_active_skill:true},{traits:[{name:'技能后免伤'}]}, {})[1],/已用过/);
for (const name of ['技能后免伤','回避后重置普攻']) {
  const tip = unitTip({traits:[{name}]},[],[]);
  assert.match(tip[1], /普攻/);
  assert.ok(!tip[1].includes(name));
}
assert.match(actionTip({kind:'move'},{mounted_on_unit_id:'m'})[1],/下马/);
"""
        script = "const LESSON_IDS=" + json.dumps(list(LESSONS)) + ";\n" + script
        result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                                capture_output=True, text=True, encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

