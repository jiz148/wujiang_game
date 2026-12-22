"""Spatial cues derive only from public, committed battle frames."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class SpatialEffectTests(unittest.TestCase):
    def check_browser_module(self, body):
        js = """
import assert from 'node:assert/strict';
import {actionMotion, attackLead, healingMotions, placeMotion} from './static/tactical/spatial-effects.js';
import {attackWindup} from './static/tactical/combat-impact.js';
const a = {x:1,y:1}, b = {x:2,y:2}, c = {x:8,y:1};
const units = [{id:'u', position:a}, {id:'t', position:b}];
const shot = {kind:'attack', actor_id:'u', target_unit_ids:['t'], source_cell:a};
""" + body
        result = subprocess.run(["node", "--input-type=module", "-e", js], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_contact_uses_committed_cell_and_only_melee_advances(self):
        self.check_browser_module("""
const close = actionMotion(shot, {units});
const far = actionMotion({...shot, target_cells:[c]}, {units});
assert.equal(close.kind, 'melee');
assert.equal(far.kind, 'ranged');
assert(attackLead(far, 410) > attackLead(close, 410));
assert(attackLead(far, 410) < 410);
assert.equal(actionMotion({...shot, metadata:{vfx_style:'shell'}}, {units}), null);
assert.equal(actionMotion(shot, {units:[]}), null);
let calls=0;
const ring = {animate(frames,options) {
  calls++;
  assert.equal(frames[0].translate,frames.at(-1).translate);
  assert(Math.abs(frames[2].offset*options.duration - 164)<0.001);
  assert(parseFloat(frames[2].translate) < 0);
}};
const stage = {querySelectorAll:()=>[{dataset:{unitId:'u'},querySelector:()=>ring}]};
attackWindup(stage, shot, close, 164, true);
attackWindup(stage, shot, far, 300, true);
globalThis.WujiangBattleFeedback = {reducedMotion:()=>true};
attackWindup(stage, shot, close, 164, true);
assert.equal(calls,1);
""")

    def test_attack_on_a_large_unit_uses_the_closest_edge(self):
        self.check_browser_module("""
const near = {x:3,y:2};
const body = [{x:4,y:2}, near];
const battle = {units:[{...units[0],occupied_cells:[a,b]}, {...units[1],occupied_cells:body}]};
const action = {...shot,target_cells:body};
assert.deepEqual(actionMotion(action,battle),{kind:'melee',distance:1,source:b,target:near});
assert.equal(actionMotion({...action,target_cells:[c,near]},battle).kind,'area');
assert.equal(actionMotion({...action,kind:'skill'},battle).kind,'area');
""")

    def test_evasion_follows_the_defender_and_does_not_invent_a_move(self):
        self.check_browser_module("""
const evade = {...shot, kind:'skill',action_code:'evasion', source_cell:c};
assert.deepEqual(actionMotion(evade,{units}),{kind:'evade', source:c,target:a});
assert.equal(actionMotion({...evade,source_cell:a},{units}).kind,'dodge');
const block = {...shot,kind:'defense',defense_reason:'shield'};
assert.equal(actionMotion(block,{units}).kind,'guard');
assert.deepEqual(actionMotion(block,{units}).target,b);
for (const reason of ['shield_break','shield_half_break'])
  assert.equal(actionMotion({...block,defense_reason:reason},{units}).kind,'shatter');
assert.equal(actionMotion({...block,defense_reason:'physical_immunity'},{units}),null);
""")

    def test_heal_requires_observed_hp_and_stable_body(self):
        self.check_browser_module("""
const before = {units:[{id:'t',position:b,hp:.25,max_hp:1}]};
const beat = {event:{...shot,kind:'skill'},delay:333};
const recover = values => healingMotions(before,{units:[{...before.units[0],hp:.5,...values}]},[beat]);
assert.deepEqual(recover({}).get(333),[{kind:'heal',target:b}]);
for (const data of [{hp:.25},{hp:.1},{max_hp:2},{id:'another'},{destroyed:true},{position:null},{banished:true}])
  assert.equal(recover(data).size,0);
assert.equal(healingMotions(null,before,[]).size,0);
const army = Array.from({length:100},(_,id)=>({id,position:{x:id%10,y:Math.floor(id/10)},hp:.25,max_hp:1}));
const groups = healingMotions({units:army},{units:army.map(u=>({...u,hp:.5}))},[]);
assert.equal(groups.size,1);
assert.equal(groups.get(0).length,100);
""")

    def test_uniform_burst_tracks_every_cell_after_resize_and_mirror(self):
        self.check_browser_module("""
const cells = Array.from({length:176},(_,i)=>({x:i%16,y:Math.floor(i/16)}));
const motion = actionMotion({...shot, kind:'skill', target_cells:cells},{units});
assert.equal(motion.kind,'area');
let d='';
const node = {firstElementChild:{firstElementChild:{getAttribute:()=>d,setAttribute:(key,v)=>d=v}},style:{}};
placeMotion(node,motion,cell=>({x:cell.x*50+25,y:cell.y*50+25,size:45}));
assert.equal(d.split('M').length-1,176);
const original = d;
placeMotion(node,motion,cell=>({x:(15-cell.x)*24+12,y:cell.y*24+12,size:20}));
assert.equal(d.split('M').length-1,176);
assert.notEqual(d,original);
assert.equal(node.style.fontSize,'20px');
""")
