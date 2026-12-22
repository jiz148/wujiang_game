"""Player-local timing, public visual deltas and the battle sound switch."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class CombatFeedbackTests(unittest.TestCase):
    def check_client(self, source):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", "import assert from 'node:assert/strict';\n" + source],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_life_effects_require_visible_summons_or_confirmed_defeats(self):
        self.check_client("""
import {unitTransitions} from './static/tactical/combat-cues.js';
const unit = (id,x) => ({id,position:{x,y:1},alive:true});
const old = {units:[unit('hero',0),unit('hidden',1),unit('dead',2),unit('away',3)]};
const summon = {...unit('bird',4),is_summon:true};
const next = {units:[unit('hero',0),unit('reveal',1),summon,
  {...unit('away',3),banished:true},{...unit('shadow',5),statuses:[{name:'隐身'}],is_summon:true}],
  destroyed_units:[{id:'dead',hp:.5,mana:2}]};
const beats = [{event:{kind:'attack',target_unit_ids:['dead']},delay:95},
  {event:{kind:'skill',target_cells:[summon.position]},delay:420}];
assert.deepEqual(unitTransitions(old,next,beats),[
  {kind:'fallen',actorId:'dead',cell:{x:2,y:1},delay:95},
  {kind:'summon',actorId:'bird',cell:summon.position,delay:420},
]);
assert.deepEqual(unitTransitions(null,next),[]);
assert.deepEqual(unitTransitions(next,next),[]);
""")

    def test_public_shield_and_dodge_banks_do_not_count_the_single_description_row(self):
        self.check_client("""
import {withStatusChanges} from './static/tactical/status-changes.js';
const frame = (shields,dodge) => ({units:[{id:'hero',position:{x:2,y:2},total_shields:shields,
  dodge_charges:dodge,status_effects:[{name:'护盾',flags:['total_shields']},{name:'回避',flags:['dodge_charges']}]}]});
const [cue] = withStatusChanges([],frame(3,1),frame(2,2));
assert.deepEqual(cue.changes,['护盾 3 → 2','回避 1 → 2']);
assert.deepEqual(cue.trends,['loss','gain']);
assert.deepEqual(withStatusChanges([],frame(3,1),frame(3,1)),[]);
""")

    def test_speed_is_local_and_each_trail_keeps_its_starting_tempo(self):
        self.check_client("""
import './static/tactical/battle-feedback.js';
import {combatDuration,sampleHealth} from './static/tactical/combat-impact.js';
let saved = '{"speed":-5,"sound":false}';
globalThis.localStorage={getItem:()=>saved,setItem:(_,v)=>saved=v};
const fx = globalThis.WujiangBattleFeedback;
fx.initialize();
assert.equal(combatDuration(300),300);
fx.toggle('speed');assert.equal(combatDuration(300),200);
fx.toggle('speed');fx.initialize();assert.equal(combatDuration(300),150);
const track={at:20,from:1,to:.5,trail:1,tempo:combatDuration(1)};
fx.toggle('speed');assert.equal(combatDuration(300),400);
assert.equal(sampleHealth(track,85).live,.5);
assert.equal(sampleHealth(track,405).done,true);
fx.toggle('motion');assert(fx.reducedMotion());
fx.toggle('speed');assert(fx.reducedMotion());
assert.equal(combatDuration(300),300);
""")

    def test_sounds_are_opt_in_throttled_and_silent_in_the_background(self):
        self.check_client("""
import './static/tactical/battle-feedback.js';
const fx = globalThis.WujiangBattleFeedback;
const log = [];
const param = {setValueAtTime(){},exponentialRampToValueAtTime(){}};
const node = name => ({frequency:param,gain:param,connect(){},stop(){},start(){log.push(name)}});
globalThis.AudioContext = class {
  state='running';currentTime=1;
  createOscillator(){return node('tone')}
  createBufferSource(){return node('noise')}
  createBiquadFilter(){return node('filter')}
  createGain(){return node('gain')}
  createBuffer(){return {getChannelData:()=>new Float32Array(8000)}}
};
fx.initialize();fx.action({kind:'move'});assert.equal(log.length,0);
fx.toggle('sound');log.length=0;
const cue = (kind,defense_reason) => {fx.action({kind,defense_reason});return log.splice(0)};
assert.deepEqual(cue('move'),['tone','noise','tone']);
assert.deepEqual(cue('move'),[]);
assert.deepEqual(cue('skill'),['tone','tone','noise']);
assert.deepEqual(cue('attack'),['noise']);
assert.deepEqual(cue('defense','shield'),['tone']);
assert.deepEqual(cue('defense','shield_break'),['noise','tone','tone','tone']);
globalThis.document={hidden:true,getElementById:()=>null};
fx.impact(1);assert.equal(log.length,0);
globalThis.document.hidden=false;
fx.impact(1);assert.deepEqual(log.splice(0),['tone','noise']);
fx.toggle('sound');
fx.action({kind:'attack',metadata:{sound:'tower'}});
assert.deepEqual(log,[]);
""")
