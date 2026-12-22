"""Hover inspection uses visible pieces and cannot affect selection or chain state."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class TacticalPeekTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "--input-type=module", "-"],
            input="""
import assert from "node:assert/strict";
import { state } from "./static/core/state.js";
import { renderTacticalPeek as peek, clearTacticalPeek as clear } from "./static/tactical/tactical-peek.js";
const box = (x, y, w) => ({left:x, right:x+w, top:y, bottom:y+w, width:w, height:w});
class Element {
  constructor(bounds = box(0, 0, 20)) {
    this.bounds = bounds;
    this.offsetWidth = bounds.width;
    this.style = {setProperty() {}, removeProperty() {}};
    this.dataset = {};
    this.children = [];
    const cls = new Set();
    this.classList = {add: (...names) => names.forEach(name => cls.add(name)),
      remove: (...names) => names.forEach(name => cls.delete(name)), contains: name => cls.has(name)};
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  remove() { world.children = world.children.filter(child => child !== this); }
  setAttribute() {}
  getBoundingClientRect() { return this.bounds; }
  querySelector(s) { return this.children.find(child => "." + child.className === s); }
  get text() { return [this.textContent, ...this.children.map(child => child.text)].join(""); }
}
const world = new Element(box(0, 0, 350)), card = new Element(), board = new Element();
const cells = Array.from({length:49}, (_, index) => {
  const cell = new Element();
  cell.dataset = {x:index%7, y:Math.floor(index/7)};
  return cell;
});
const marked = cls => cells.filter(c => c.classList.contains(cls));
const piece = new Element(box(150, 150, 40));
piece.dataset.unitId = "a";
piece.querySelector = () => piece;
world.querySelectorAll = s => s.includes(".board-piece") ? [piece] : [piece, ...cells];
board.querySelectorAll = () => cells;
globalThis.document = {createElement:() => new Element(), querySelectorAll:() => [],
  getElementById:id => ({"board-world":world, "hover-card":card, board})[id]};
const a = {id:"a", name:"巨盾剑士", position:{x:3,y:3}, player_id:1, owner_seat_id:1,
  hp:1, max_hp:1, mana:3.5, max_mana:4, total_shields:0, dodge_charges:0,
  stats:{attack:3, defense:4, speed:1, attack_range:2}};
const hidden = {id:"hidden", name:"未公开", position:null, player_id:2};
const turns = [{unitId:"hidden"}, {unitId:"a"}, {unitId:"a"}];
state.screen = "battle";
state.room = {viewer_team_id:1, seats:[{player_id:1, name:"听风"}]};
state.battle = {units:[a,hidden], active_turn_unit_id:a.id, active_units:[{unit_id:a.id, actions:{
  attacks_left:2, can_move:true, actions:[{kind:"move", preview:{selection:{max_steps:1}}}]}}]};
""" + checks,
            cwd=Path(__file__).resolve().parents[1], timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_attack_card_uses_public_sources_and_keeps_scroll_across_updates(self):
        self.run_js("""
const {paintAttackPreview, scrollAttackPreview} = await import("./static/tactical/attack-preview.js");
const stage = new Element(box(0,0,800)), focus = new Element();
stage.clientWidth = stage.clientHeight = 800;
board.children = cells;
state.battle.board = {width:7};
state.room.viewer_player_id = state.battle.input_player = 1;
const target = {...a, id:"b", player_id:2, position:{x:4,y:3},
  raw_trait_text:"弧形攻击；交换位置后重置大招", raw_skill_text:"穿刺 锁链 震开"};
state.battle.units.push(target);
Object.assign(state,{selectedUnitId:a.id, selectedActionCode:"attack", hoveredUnitId:target.id});
const find = document.getElementById;
document.getElementById = id => ({"attack-preview":card,"attack-focus":focus,"board-stage":stage})[id] || find(id);
card.classList.toggle = (name,on) => on ? card.classList.add(name) : card.classList.remove(name);
const parts = new Map(), source = () => card.children.find(node=>node.className==="peek-sources");
card.querySelector = selector => {
  if (selector===".peek-sources") return source();
  if (!parts.has(selector)) parts.set(selector,new Element());
  return parts.get(selector);
};
const info = {name:target.name,amount:"0.25",cost:"普攻 1 → 0"};
paintAttackPreview(info,target);
const pane = source();
assert.equal(pane.text,"特性1弧形攻击特性2交换位置后重置大招技能原文"+target.raw_skill_text);
assert.match(card.querySelector(".attack-preview__values b").textContent,/0.25/);
pane.remove = () => {card.children = card.children.filter(n=>n!==pane);};
Object.assign(pane,{clientHeight:65,scrollHeight:240,contains:()=>false});
const event = {deltaMode:1,deltaY:2,preventDefault(){this.prevented=true;},
  target:{closest:()=>({dataset:{unitId:target.id}})}};
assert.equal(scrollAttackPreview({...event,ctrlKey:true}),false);
assert.equal(scrollAttackPreview({...event,target:{closest:()=>piece}}),false);
assert.equal(scrollAttackPreview(event),true);
assert.equal(event.prevented,true);
paintAttackPreview(info,{...target,mana:1});
assert.equal(source(),pane);
assert.equal(source().scrollTop,36);
paintAttackPreview(info,{...target,raw_skill_text:"飞跃"});
assert.equal(source().text,"特性1弧形攻击特性2交换位置后重置大招技能原文飞跃");
assert.equal(source().scrollTop,36);
paintAttackPreview(null,null);
assert.equal(scrollAttackPreview(event),false);
""")

    def test_invincibility_uses_active_flags_and_preserves_separate_sources(self):
        self.run_js("""
const { publicEffects } = await import("./static/tactical/unit-status.js");
a.magic_immunity = a.physical_immunity = true;
a.status_effects = [{name:"钢钻甲潜伏", flags:["magic_immunity","physical_immunity"]}];
assert.deepEqual(publicEffects(a).map(effect => effect.text), ["无敌"]);
peek(a, turns);
assert.match(card.text, /无敌/);
a.status_effects = [{name:"甲", flags:["magic_immunity"]}, {name:"乙", flags:["physical_immunity"]}];
assert.deepEqual(publicEffects(a).map(effect => effect.text), ["魔免", "物免"]);
const suppressed = {...a, physical_immunity:false,
  status_effects:[{name:"钢钻甲潜伏", flags:["magic_immunity"]}]};
state.battle = {...state.battle, units:[suppressed,hidden]};
assert.deepEqual(publicEffects(suppressed).map(effect => effect.text), ["魔免"]);
peek(suppressed, turns);
assert.match(card.text, /魔免/);
assert.doesNotMatch(card.text, /无敌/);
""")

    def test_wheel_reads_hovered_unit_and_leaves_other_targets_alone(self):
        self.run_js("""
const {scrollBoardPeek, scrollTacticalPeek} = await import("./static/tactical/tactical-peek.js");
a.raw_skill_text = "长技能说明";
a.occupied_cells = [a.position,{x:4,y:3}];
state.hoveredUnitId = a.id;
peek(a, turns);
const pane = card.querySelector(".peek-sources");
let top = 0;
Object.assign(pane, {clientHeight:100, scrollHeight:360, contains:n=>n===pane});
Object.defineProperty(pane,"scrollTop",{
  get:()=>top, set:y=>{top=Math.max(0,Math.min(y,pane.scrollHeight-pane.clientHeight));}
});
const target = dataset => ({closest:()=>({dataset})});
const wheel = (options={},handled=true) => {
  let prevented = false;
  const event = {deltaY:32,target:target({x:"4",y:"3"}),...options,
    preventDefault(){prevented=true;}};
  const before = top;
  assert.equal(Boolean(scrollBoardPeek(event)),handled);
  assert.equal(prevented,handled);
  if(!handled) assert.equal(top,before);
};
wheel();
assert.equal(top,32);
wheel({target:target({unitId:"a"}),deltaMode:1,deltaY:2});
assert.equal(top,68);
wheel({deltaMode:2,deltaY:1});
assert.equal(top,168);
wheel({deltaY:800});
wheel();
assert.equal(top,260);
wheel({deltaY:-800});
wheel({deltaY:-100});
assert.equal(top,0);
for(const option of [{target:target({x:"5",y:"3"})},{target:target({unitId:"rider",x:3,y:3})},
    {target:{closest:()=>null}},{ctrlKey:true},{metaKey:true},{deltaY:0}]) wheel(option,false);
state.hoveredUnitId = "";
wheel({},false);
state.hoveredUnitId = a.id;
state.selectedActionCode = "move";
wheel({},false);
state.selectedActionCode = "";
state.aiPreview = {};
wheel({},false);
state.aiPreview = null;
scrollTacticalPeek({target:pane,deltaY:70,preventDefault(){assert.fail("Native scroll was canceled");}});
assert.equal(top,0);
pane.scrollHeight = 101;
wheel({},false);
clear();
wheel({},false);
""")

    def test_peek_respects_opening_dialogue_even_without_reading_or_result_class(self):
        self.run_js("""
const stage = new Element(box(0,0,800));
const advice = new Element({...box(12,12,316), bottom:102, height:90});
const lookup = document.getElementById;
document.getElementById = id => ({"board-stage":stage,"turn-advice":advice})[id] || lookup(id);
card.offsetParent = world;
card.bounds = box(0,0,326);
const styles = {};
card.style.setProperty = (k,v) => { styles[k] = parseFloat(v); };
piece.bounds = box(540,200,42);
peek(a,turns);
assert.equal(styles['--peek-left'],12);
assert.equal(styles['--peek-top'],112);
clear();
stage.bounds = box(0,0,410);
piece.bounds = box(245,28,36);
peek(a,turns);
assert.equal(styles['--peek-top'],112);
assert.ok(styles['--peek-top'] + styles['--peek-max'] <= stage.bounds.bottom);
clear();
advice.bounds = box(0,0,0);
piece.bounds = box(540,200,42);
peek(a,turns);
assert.equal(styles['--peek-top'],6);
""")

    def test_aiming_card_avoids_undo_and_restores_full_text_after_targeting(self):
        self.run_js("""
const elements = {"board-stage":new Element(box(0,0,420)), "selection-tools":new Element(box(8,8,120))};
const lookup = document.getElementById;
document.getElementById = id => elements[id] || lookup(id);
card.offsetParent = world;
card.bounds = box(0,0,180);
const styles = {};
card.style.setProperty = (key,value) => { styles[key] = value; };
a.raw_skill_text = "完整技能说明";
state.hoveredUnitId = a.id;
state.selectedActionCode = "attack";
peek(a, turns);
assert(card.classList.contains("peek-aiming"));
assert(Number.parseFloat(styles["--peek-left"]) > 128);
state.selectedActionCode = "";
peek(a, turns);
assert(!card.classList.contains("peek-aiming"));
assert.match(card.text,/完整技能说明/);
""")

    def test_reference_ranges_and_read_only_order(self):
        self.run_js("""
const before = structuredClone(state.battle);
peek(a, turns);
peek(a, turns);
assert.match(card.text, /巨盾剑士下一位红队 · 听风 · 席位 1/);
assert.match(card.text, /移动最多 1 格 · 普攻剩 2 次/);
assert(card.text.includes("血1 / 1魔3.5 / 4攻3守4速1范2"));
assert.doesNotMatch(card.text, /护盾|闪避|未公开/);
assert.equal(marked("peek-move").length, 8);
assert.equal(marked("peek-attack").length, 16);
assert.equal(world.text, "+1");
assert(piece.classList.contains("peek-unit"));
assert.deepEqual(state.battle, before);
state.battle = {...before, active_units:[{unit_id:"a", actions:{can_move:false, attacks_left:0}}]};
peek(a, turns);
assert.equal(marked("peek-move").length + marked("peek-attack").length, 0);
state.battle = before;
state.selectedActionCode = "move";
cells[0].classList.add("is-preview");
peek(a, turns);
assert.equal(marked("peek-move").length + marked("peek-attack").length, 0);
assert.equal(world.text, "+1");
peek(hidden, turns);
assert.equal(card.text + world.text, "");
assert.equal(marked("is-preview").length, 1);
assert(!piece.classList.contains("peek-unit"));
""")

    def test_chain_prefers_actual_recipients_and_preserves_explicit_empty_list(self):
        self.run_js("""
const action = {target_unit_ids:["a"]};
state.battle.pending_chain = {current_unit_id:"a", queued_action:action};
peek(a, turns);
assert.match(card.text, /本段受影响/);
action.reaction_target_unit_ids = [];
state.battle = {...state.battle};
peek(a, turns);
assert.doesNotMatch(card.text, /本段受影响/);
action.target_unit_ids = [];
action.reaction_target_unit_ids = ["a"];
state.battle = {...state.battle};
peek(a, turns);
assert.match(card.text, /本段受影响/);
""")

    def test_queued_reaction_not_mistaken_for_a_confirmed_block(self):
        self.run_js("""
const shield = {actor_id:"a", display_name:"盾击", payload:{action_code:"shield_bash",
  description:"0.5魔；每个武将回合一次，被影响时连锁；挡下一次可能损血的伤害。"}};
state.battle.pending_chain = {current_unit_id:"other", chosen_reactions:[shield]};
peek(a, turns);
assert.match(card.text, /盾击已选 · 待结算挡下一次可能损血的伤害。/);
assert.equal(marked("peek-move").length + marked("peek-attack").length, 0);
state.battle = {...state.battle, active_turn_unit_id:"other", pending_chain:null, visual_events:[
  {actor_id:"a", action_type:"reaction_skill", action_code:"shield_bash"},
  {actor_id:"other", action_type:"attack", target_unit_ids:["a"]}]};
peek(a,turns);
assert.doesNotMatch(card.text, /已挡下/);
state.battle = {...state.battle, logs:["巨盾剑士 连锁使用【盾击】。", "巨盾剑士 的盾击挡下下一次伤害。"]};
peek(a,turns);
assert.match(card.text, /盾击已挡下一次伤害/);
state.battle = {...state.battle, units:[a, {...a,id:"twin"}]};
peek(a,turns);
assert.doesNotMatch(card.text, /已挡下/);
""")

    def test_original_traits_for_own_and_opposing_units_preserve_action_info(self):
        self.run_js("""
a.name = "鹰";
a.raw_trait_text = "飞行；弧形攻击；此单位；每回合少移动的格数加到速上；速最高9；移动后重置速";
a.raw_skill_text = "穿刺 （大） 分身 夜叉【1（破魔；无视魔免；3轮） ￥天空纽带（范10；只能对直线上最近的己方单位使用）";
a.skills = [{name:"穿刺（大）",description:"不应重复显示"},
  {name:"夜叉",source_fragment:"夜叉【1（破魔；无视魔免；3轮）",description:"缩写"},
  {name:"天空纽带",source_fragment:"￥天空纽带（范10；只能对直线上最近的己方单位使用）"}];
a.traits = [{name:"飞行",source_fragment:"飞行",description:"不应重复显示"},
            {name:"弧形攻击",source_fragment:"弧形攻击"},
            {name:"鹰蓄速",source_fragment:"每回合少移动的格数加到速上",description:"缩写"}];
const before = structuredClone(a);
peek(a,turns);
assert(card.text.includes("普攻剩 2 次"));
const original = "特性1飞行特性2弧形攻击特性3此单位特性4每回合少移动的格数加到速上特性5速最高9特性6移动后重置速";
assert(card.text.includes(original) && !card.text.includes("鹰蓄速"));
assert(card.text.includes("技能原文" + a.raw_skill_text));
assert(!card.text.includes("缩写") && !card.text.includes("不应重复显示"));
assert.deepEqual(a,before);
clear();
state.room.viewer_team_id = 2;
peek(a,turns);
assert.equal(card.text.split(original).length,2);
assert.equal(card.text.split(a.raw_skill_text).length,2);
assert(!card.text.includes("不应重复显示"));
clear();
peek(hidden,turns);
assert(!card.text.includes("鹰"));
""")

    def test_unbound_and_missing_sources_are_not_labeled_as_original_text(self):
        self.run_js("""
a.raw_skill_text = "无";
a.raw_trait_text = "无";
a.skills = [{name:"临时防护",description:"只在本轮生效。"}];
a.traits = [{name:"临时飞行",description:"可以越过单位。"}];
peek(a,turns);
assert(card.text.includes("临时防护只在本轮生效。"));
assert(card.text.includes("特性1可以越过单位。") && !card.text.includes("临时飞行"));
assert(!card.text.includes("原文"));
clear();
a.skills = [];
a.traits = [];
a.raw_skill_text = "未分段的武将技能原文";
a.raw_trait_text = "未分段的武将特性原文";
peek(a,turns);
assert(card.text.includes(a.raw_skill_text) && card.text.includes(a.raw_trait_text));
""")

    def test_large_footprint_and_skill_card_cleanup(self):
        self.run_js("""
a.occupied_cells = [{x:3,y:3},{x:4,y:3}];
a.total_shields = 2;
a.dodge_charges = 1;
state.room.viewer_team_id = 2;
a.traits = [{name:"受攻击蓄能", description:"每次被声明普通攻击，获得2魔力点。"}];
peek(a, turns);
assert.match(card.text, /特性1每次被声明普通攻击，获得2魔力点。/);
assert.match(card.text, /护盾 2 · 闪避 1/);
assert.equal(marked("peek-move").length, 10);
assert(!marked("peek-attack").includes(cells[25]));
const skill = new Element();
skill.textContent = "技能原文";
card.replaceChildren(skill);
clear();
assert.equal(card.text, "技能原文");
assert(!card.classList.contains("is-empty"));
assert.equal(world.text, "");
""")
