"""Short frontend checks for battle choice text and pointer gestures."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class ChoiceReaderTests(unittest.TestCase):
    def run_js(self, script):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import {optionDetail, effectChoice, percentageChoices, choiceMarkup, skillChoice, skillRemaining}
  from './static/tactical/choice-info.js';
import {bindReader, activeReader} from './static/tactical/choice-reader.js';
""" + script],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_self_cast_waits_for_choice_without_board_target(self):
        self.run_js("""
const {state}=await import('./static/core/state.js');
const {actionNeedsTarget}=await import('./static/tactical/targeting.js');
state.battle={};
const self={kind:'skill',target_mode:'self',preview:{requires_target:false}};
assert(!actionNeedsTarget(self));
const selection={mode:'option',options:[{code:'trait:0',label:'飞行'}]};
assert(actionNeedsTarget({...self,preview:{...self.preview,selection}}));
""")

    def test_percentage_control_only_replaces_a_complete_scale(self):
        self.run_js("""
const choices=Array.from({length:101},(_,i)=>({code:String(i),label:i+'%'}));
assert(percentageChoices(choices));
assert(!percentageChoices(choices.slice(1)));
choices[42].disabled=true;
assert(!percentageChoices(choices));
choices[42]={code:'41',label:'41%'};
assert(!percentageChoices(choices));
""")

    def test_insect_summon_shows_distinct_names_and_preserves_target_values(self):
        self.run_js("""
const {state}=await import('./static/core/state.js');
const {displayActions}=await import('./static/tactical/vfx.js');
const labels={'bitter:1,1':'苦虫 1,1','strange:1,1':'怪虫 1,1'};
state.battle={units:[],pending_damage_choice:{kind:'optional_unit_selection',unit_id:'mist',
  options:Object.keys(labels),choice_context:{option_labels:labels}}};
const choices=displayActions().slice(0,2);
assert.deepEqual(choices.map(item=>item.name),Object.values(labels));
assert.deepEqual(choices.map(item=>item.target_unit_id),Object.keys(labels));
""")

    def test_option_zero_is_scoped_to_current_prompt_and_escaped(self):
        self.run_js("""
const action={kind:'damage_choice',target_unit_id:0};
const trait={kind:'trait',name:'特性2',source:'<来源>',description:'每个回合结束后血变满'};
const effect={kind:'effect',name:'攻+2',description:'本回合攻击+2'};
const current=optionDetail(action,{option_details:{0:trait}});
assert.equal(current,trait);
assert.equal(optionDetail(action,{option_details:{0:effect}}),effect);
assert.equal(optionDetail(action,{}),undefined);
assert.equal(optionDetail({...action,target_unit_id:'toString'},{option_details:{}}),undefined);
const html=choiceMarkup(current,s=>s.replaceAll('<','&lt;'));
assert(html.includes('特性2')&&html.includes(trait.description));
assert(!html.includes('<来源>')&&html.includes('&lt;来源'));
const rescue=optionDetail({...action,description:'以0魔救回'}, {option_details:{0:{kind:'unit',name:'友军'}}});
assert.equal(rescue.description,'以0魔救回');
const selection={choice_template:'按 {choice} 结算'};
const spell={name:'契约',preview:{selection}};
for(const label of ['0%','35%','100%']) {
  assert.equal(effectChoice({label},spell).description,'按 '+label+' 结算');
}
assert.equal(effectChoice({label:'30%',description:'独立效果'},spell).description,'独立效果');
""")

    def test_copied_skill_keeps_caster_cost_and_limits_but_uses_original_text(self):
        self.run_js("""
const source={name:'原持有者',skills:[{code:'fire',name:'火',mana_cost:4,
  source_fragment:'火（发射火球）',max_uses_per_turn:1,uses_this_turn:1}]};
const copy={code:'fire',name:'火',action:{mana_cost:1,max_uses_per_turn:1,uses_this_turn:0}};
const detail=skillChoice(copy,source,'mimic_skill');
assert.equal(detail.cost,'1 魔力点 + 费 1 魔');
assert.equal(detail.description,source.skills[0].source_fragment);
assert.equal(detail.remaining,'本回合剩 1 次');
assert.equal(skillChoice({...copy,action:{mana_cost:0}},source,'xiaoyue_release').cost,'不费魔');
assert.equal(skillChoice({...copy,choice_detail:{cost:'本次按目标数计费'}},source,'mimic_skill').cost,
  '1 魔力点 + 本次按目标数计费');
assert.equal(skillRemaining(source.skills[0]),'本回合剩 0 次');
assert.equal(skillRemaining({...copy.action,preview:{selection:{choices:[{code:'free'},{code:'paid'}]}}}),'');
assert.equal(skillRemaining({max_uses_per_battle:1,additional_battle_uses:1,uses_this_battle:2,
  window_remaining_uses:0,cooldown_remaining:2}),'冷却剩 2 个己方回合 · 本周期剩 0 次 · 本场剩 0 次');
""")

    def test_summon_sheet_displays_all_five_stats_including_zero(self):
        self.run_js("""
const unit={kind:'unit',name:'世界树',stats:{defense:7,attack:0,attack_range:1,mana:0,speed:0},
  skills:[{name:'藤蔓',description:'牵引',cost:'不费魔'}],traits:[{name:'周围友军魔免'}]};
const html=choiceMarkup(unit,s=>s).replace(/<[^>]+>/g,'');
assert(html.includes('攻 0守 7速 0范 1魔 0'));
assert(html.includes('技能藤蔓不费魔牵引特性特性1周围友军魔免'));
assert(choiceMarkup({...unit,skills:[]},s=>s).includes('　无'));
""")

    def test_mouse_touch_drag_and_disconnected_button_do_not_submit_twice(self):
        self.run_js("""
const card=Object.assign(new EventTarget(),{contains:()=>false,scrollHeight:230,clientHeight:80,scrollTop:0});
globalThis.document=Object.assign(new EventTarget(),{getElementById:()=>card});
let visible=false, submits=0, timer;
globalThis.setTimeout=fn=>{timer=fn; return 1};
globalThis.clearTimeout=()=>timer=null;
const button=Object.assign(new EventTarget(),{
  isConnected:true,contains:()=>false,closest:()=>null,matches:()=>false});
bindReader(button,{show(){visible=true},hide(){visible=false},detail:()=>({name:'特性'})});
button.addEventListener('click',()=>submits++);
function fire(type,props={}) {
  const event=Object.assign(new Event(type,{cancelable:true}),{
    pointerType:'touch',clientX:10,clientY:10,isPrimary:true,detail:1,...props});
  button.dispatchEvent(event);
  return event;
}
fire('pointerenter',{pointerType:''});
assert(visible); assert(activeReader());
assert(fire('wheel',{deltaMode:1,deltaY:2}).defaultPrevented);
assert.equal(card.scrollTop,36);
fire('pointerleave',{pointerType:''});
assert(!visible);
globalThis.matchMedia=()=>({matches:true});
fire('pointerenter',{pointerType:'mouse'});
assert(!visible);
delete globalThis.matchMedia;
fire('pointerdown'); timer(); fire('pointerup');
assert(fire('click').defaultPrevented);
assert(visible); assert.equal(submits,0);
fire('pointerdown'); fire('pointerup'); fire('click');
assert(!visible); assert.equal(submits,1);
fire('pointerdown'); fire('pointermove',{clientY:42}); assert(!timer);
fire('pointerup'); fire('click'); assert.equal(submits,1);
fire('click',{detail:0}); assert.equal(submits,2);
fire('pointerenter',{pointerType:'mouse'});
button.isConnected=false;
assert.equal(activeReader(),null);assert(!visible);
""")

