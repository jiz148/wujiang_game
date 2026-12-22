"""BP skill reference, live costs, and wheel placement. No server required."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class ActionReadabilityTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import {actionSkillText, actionWithSkillDetails, actionWheelPosition}
  from './static/tactical/action-readability.js';
""" + checks],
            cwd=Path(__file__).resolve().parents[1],
            timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reference_is_bound_to_one_skill_and_bare_titles_keep_the_description(self):
        self.run_js("""
const skill = {id:'s1', kind:'skill', code:'wall', name:'光墙', mana_cost:1,
  source_fragment:'光墙（保护多个友方目标）', description:'每个目标费 1 魔'};
const unit = {id:'u1', skills:[skill], raw_skill_text:'另一招（光墙挡不住此技能） 光墙'};
const reaction = {kind:'skill', unit_id:'u1', code:'wall', action_name:'光墙', description:'本次只可选一人'};
assert.deepEqual(actionSkillText(reaction,unit), {original:skill.source_fragment, supplement:reaction.description});
assert.equal(actionWithSkillDetails(reaction,unit).mana_cost,1);
assert.equal(actionWithSkillDetails({...reaction,mana_cost:0},unit).mana_cost,0);
for (const change of [{id:'s2'},{unit_id:'u2'},{code:'copied'},{_mimicSourceId:'other'},{action_name:'光墙·改'}]) {
  assert.equal(actionSkillText({...reaction,...change},unit).original,'');
}
assert.equal(actionSkillText(reaction,{...unit,skills:[skill,{...skill,id:'s2'}]}).original,'');
for (const source_fragment of ['光墙','￥光墙','【1光墙','']) {
  assert.deepEqual(actionSkillText({...skill,source_fragment}),{original:'',supplement:skill.description});
}
assert.equal(actionSkillText({...skill,description:skill.source_fragment}).supplement,'');
""")

    def test_crow_pressure_shares_a_tile_badge_but_keeps_each_field_source(self):
        self.run_js("""
import {state} from './static/core/state.js';
import {fieldEffects} from './static/tactical/vfx.js';
import {cellFieldEffects, fieldEffectMarker, fieldEffectsByCell} from './static/tactical/targeting.js';
const cells = [{x:2, y:3}];
const crow = {name:"超级信鸦威压", board_marker:"超级", description:"多只报信乌鸦效果不叠加", cells};
const other = {name:"超级火墙", board_marker:"火墙", cells};
const sources = Object.freeze([other, crow, {...crow}, other,
  {name:"报信乌鸦威压", description:"同名效果不叠加", cells}]);
state.battle = {field_effects:sources};
const markers = fieldEffectsByCell().get("2,3");
assert.deepEqual(markers.map(fieldEffectMarker), ["火墙","威压","火墙"]);
assert.deepEqual(cellFieldEffects(sources), markers);
assert.equal(markers[1].name,"超级信鸦威压、报信乌鸦威压");
assert.equal(fieldEffects(), sources);
assert.equal(crow.board_marker,"超级");
""")

    def test_wheel_uses_phone_margins_and_avoids_neighboring_units(self):
        self.run_js("""
const phone = {width:378,height:640};
const board = {left:12,right:366,top:198,bottom:442};
const actor = {left:80,right:102,top:263,bottom:285};
const above = actionWheelPosition(phone,actor,board,[actor],318,108,8);
assert(above.top >= 8 && above.top+108 < board.top);
assert(above.left >= 8 && above.left+318 <= phone.width-8);
const below = actionWheelPosition(phone,actor,board,[actor,{left:0,right:375,top:0,bottom:190}],318,108,8);
assert(below.top > board.bottom && below.top+108 < phone.height);
const lower = {...actor,top:395,bottom:417};
assert(actionWheelPosition(phone,lower,board,[lower],318,108,8).top > board.bottom);
const atTop = {...actor,top:20,bottom:42};
const near = actionWheelPosition(phone,atTop,{...board,top:10},[atTop],318,108,8);
assert(near.top > atTop.bottom && near.top <= atTop.bottom+24);
const fighter = {left:325,right:368,top:210,bottom:253};
const neighbor = {left:456,right:580,top:160,bottom:264};
const safe = actionWheelPosition({width:1180,height:600},fighter,null,[fighter,neighbor],210,165,8);
assert(safe.left+210 <= fighter.left);
assert.equal(safe.overlap,0);
""")

    def test_zoomed_wheel_stays_by_actor_and_clears_the_three_clones(self):
        self.run_js("""
const stage = {width:1024,height:550};
const cell = (x,y) => ({left:205+x*81,right:277+x*81,top:226+y*81,bottom:298+y*81});
const actor = cell(0,0);
const pieces = [actor,cell(2,-1),cell(3,-2),cell(4,-1)].map(b => ({...b,top:b.top-20}));
const wide = [];
for(let y=-3;y<=4;y++) for(let x=-1;x<=5;x++) wide.push(cell(x,y));
for(const stops of [[],wide]) {
  const {left,top} = actionWheelPosition(stage,actor,null,pieces,277,157,8,stops);
  const right = left+277, bottom = top+157;
  assert(left >= 8 && right <= stage.width-8 && top >= 8 && bottom <= stage.height-8);
  for(const b of pieces) assert(left>=b.right || right<=b.left || top>=b.bottom || bottom<=b.top);
  const gap = Math.hypot(Math.max(0,left-actor.right,actor.left-right),
                         Math.max(0,top-actor.bottom,actor.top-bottom));
  assert(gap <= 24, 'Wheel drifted away by '+gap+'px');
}
""")

    def test_wheel_can_use_a_clear_corner_when_adjacent_sides_are_blocked(self):
        self.run_js("""
const stage = {width:1200,height:780};
const actor = {left:540,right:660,top:330,bottom:450};
const pieces = [actor, {left:480,right:530,top:345,bottom:395},
  {left:670,right:720,top:345,bottom:395}, {left:580,right:630,top:270,bottom:320},
  {left:580,right:630,top:460,bottom:510}];
const wheel = actionWheelPosition(stage,actor,null,pieces,270,160,8);
assert.equal(wheel.overlap,0);
assert(wheel.top >= actor.bottom && wheel.top <= actor.bottom+24);
assert(wheel.left >= actor.right && wheel.left <= actor.right+24);
""")

    def test_action_list_and_hover_keep_the_whole_name_and_refresh_the_cost(self):
        self.run_js("""
function element() {
  return {children:[],dataset:{},classList:{add(){},remove(){}},addEventListener(){},
          append(...items){this.children.push(...items)},get childElementCount(){return this.children.length},
          set innerHTML(value){this.markup=value;this.children=[]},get innerHTML(){return this.markup}};
}
const panel=element(), hover=element();
globalThis.document={getElementById:id=>id==='action-panel'?panel:hover,createElement:element,
  querySelector:()=>null,addEventListener(){}};
globalThis.window={addEventListener(){}};
const {state}=await import('./static/core/state.js');
const {renderActionPanel,renderHoverCard}=await import('./static/tactical/battle-ui.js');
const skill = {kind:'skill',code:'test',name:'连锁技能的完整名称',mana_cost:1.5,timing:'active',
  available:true,max_uses_per_battle:1,max_uses_per_turn:null,description:'当前补充',
  source_fragment:'连锁技能的完整名称（攻击 < 4）'};
const actor = {id:'u',name:'武将',player_id:1,raw_skill_text:skill.source_fragment,skills:[skill]};
state.screen='battle';state.room={viewer_player_id:1};state.selectedUnitId=actor.id;
state.battle={input_player:1,units:[actor],active_units:[{unit_id:actor.id,actions:{actions:[skill]}}]};
state.hoveredActionCode=skill.code;
renderActionPanel(); renderHoverCard();
for(const text of [panel.children[0].children[0].innerHTML,hover.innerHTML]) {
  assert(text.includes(skill.name)&&text.includes('1.5 魔')&&text.includes('攻击 &lt; 4'));
  assert(!text.includes('次数不限')&&!text.includes(skill.description));
}
assert(panel.children[0].children[1].innerHTML.includes(skill.description));
assert(panel.children[1].innerHTML.includes('完整技能原文'));
skill.mana_cost=2.5;
renderActionPanel(); renderHoverCard();
assert(panel.children[0].children[0].innerHTML.includes('2.5 魔'));
assert(hover.innerHTML.includes('2.5 魔'));
""")
