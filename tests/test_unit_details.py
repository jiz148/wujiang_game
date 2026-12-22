"""The battle dock reads the inspected snapshot without altering a staged action."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class UnitDetailsTests(unittest.TestCase):
    def run_js(self, assertions):
        setup = """
import assert from "node:assert/strict";
class Element {
  constructor(tag) {
    this.tag = tag; this.dataset = {}; this.style = {}; this.children = []; this.scrollTop = 0;
  }
  setAttribute(key, value) { this[key] = value; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  get firstElementChild() { return this.children[0]; }
  get childElementCount() { return this.children.length; }
  get text() { return [this.textContent, ...this.children.map(child => child.text)].join(" "); }
  get all() { return [this, ...this.children.flatMap(child => child.all)]; }
  querySelectorAll(selector) {
    return this.all.filter(el => el.tag === "details" && (selector === "details" || el.open));
  }
}
const panel = new Element("div");
globalThis.document = {getElementById: id => id === "selected-card" && panel,
  createElement: tag => new Element(tag), addEventListener() {}};
globalThis.window = {addEventListener() {}};
const {state} = await import("./static/core/state.js");
const {renderUnitDetails} = await import("./static/tactical/unit-details.js");
const actor = {id:"ally", player_id:1};
const target = {id:"enemy", player_id:2, owner_seat_id:3, name:"岩兵", position:{x:3,y:2},
  role:"狂战", race:"石人", attribute:"土", hp:0.75, max_hp:1, mana:0, max_mana:4,
  base_stats:{attack:3}, stats:{attack:4, defense:5, speed:3, attack_range:1, mana:0}, mana_points:1,
  status_effects:[{name:"巨大化", status_id:"s", description:"每层守+1", source:"岩兵 · 巨大化",
    source_text:"每本人轮一次", duration_text:"至本次连锁结束"}],
  statuses:[{id:"s", stacks:2, name:"巨大化", duration:3}],
  skills:[{kind:"skill",name:"巨大化",code:"rock_grow",source_fragment:"巨大化（扩大一圈）",
    mana_cost_text:"费 2 魔力点",description:"选择完整正方形。"}],
  traits:[{name:"回血耗点", description:"实际回血后魔力点-1。"}]};
state.screen = "battle";
state.room = {viewer_player_id:1, viewer_team_id:1, seats:[
  {team_id:2,player_id:2,name:"队友"}, {team_id:2,player_id:3,name:"玩家<三>"}]};
state.battle = {units:[actor,target]};
state.selectedUnitId = actor.id; state.selectedActionCode = "attack";
state.stagedPayload = {target_unit_id:target.id};
const byClass = cls => panel.all.find(node => node.className?.split(" ").includes(cls));
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", setup + assertions],
            cwd=Path(__file__).resolve().parents[1], timeout=8, capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_attachment_links_switch_dossiers_without_switching_actor(self):
        self.run_js("""
target.position = {x:2,y:1};
Object.assign(actor, {name:"双头蛇",position:target.position,
  statuses:[{name:"双头蛇捆绑",carrier_id:target.id}]});
const staged = structuredClone(state.stagedPayload);
const options = {inspectRelated:id=>renderUnitDetails(state.battle.units.find(u=>u.id===id),options)};
renderUnitDetails(target,options);
const link = () => byClass("unit-attachment-link");
assert(link().text.includes("附身者 · 双头蛇"));
link().onclick();
assert.equal(panel.dataset.unitId,actor.id);
assert(link().text.includes("宿主 · "+target.name));
link().onclick();
assert.equal(panel.dataset.unitId,target.id);
assert.equal(state.selectedUnitId,actor.id);
assert.deepEqual(state.stagedPayload,staged);
actor.statuses = [];
renderUnitDetails(target,options);
assert.equal(link(),undefined);
""")

    def test_public_profile_effects_stats_and_abilities(self):
        self.run_js("""
renderUnitDetails(target);
for (const text of ["敌方", "蓝队", "席位 3", "玩家<三>", "狂战 · 石人 · 土", "0.75 / 1", "0 / 4",
    "巨大化 ×2", "岩兵 · 巨大化", "每层守+1", "至本次连锁结束", "每本人轮一次",
    "费 2 魔力点", "巨大化（扩大一圈）", "选择完整正方形。", "实际回血后魔力点-1。"]) {
  assert(panel.text.includes(text), text);
}
assert(!panel.text.includes("队友") && !panel.text.includes("剩余 3"));
assert.deepEqual(byClass("unit-details-stats").children.map(n => n.text.trim()),
  ["攻 4", "守 5", "速 3", "范 1", "魔 4"]);
assert.equal(byClass("status-link").dataset.inspectStatus, "enemy");
assert.equal(panel.dataset.unitId, "enemy");
assert(byClass("selected-card__bar").firstElementChild.style.width.includes("--hp-live"));
assert.equal(state.selectedUnitId, "ally");
assert.equal(state.selectedActionCode, "attack");
assert.deepEqual(state.stagedPayload, {target_unit_id:"enemy"});
""")

    def test_filter_includes_instant_and_dual_skills_without_changing_the_action(self):
        self.run_js("""
const skill = (name,timing) => ({kind:"skill",name,code:name,timing,description:"实战说明",
  source_fragment:name + "（原始效果）"});
target.skills = [skill("剑舞","active"), skill("盾击","passive"), skill("回避","reaction"),
  skill("激活残焰","instant"), {...skill("收枪舞步","active"),reaction_timing:"passive"}];
target.raw_skill_text = target.skills.map(s => s.source_fragment).join(" ");
const before = structuredClone(target);
const filters = () => byClass("unit-skill-filters").children;
const rows = () => panel.all.filter(n => n.className === "unit-details-skill" && !n.hidden);
const names = () => rows().map(n => n.firstElementChild.firstElementChild.textContent);
renderUnitDetails(target);
assert.deepEqual(names(),target.skills.map(s=>s.name));
assert.deepEqual(filters().map(b=>b.firstElementChild.textContent),["5","3","4"]);
filters()[1].onclick();
assert.deepEqual(names(),["剑舞","激活残焰","收枪舞步"]);
assert.equal(filters()[1]["aria-pressed"],"true");
assert(panel.all.find(n=>n.dataset.note==="技能").hidden);
filters()[2].onclick();
assert.deepEqual(names(),["盾击","回避","激活残焰","收枪舞步"]);
assert.deepEqual(target,before);
renderUnitDetails({...target,mana:1.5});
assert.equal(filters()[2]["aria-pressed"],"true");
assert.deepEqual(names(),["盾击","回避","激活残焰","收枪舞步"]);
const reader = new Element("div");
renderUnitDetails(target,{embeddedPanel:reader});
assert.equal(reader.dataset.skillFilter,"all");
assert(!reader.all.some(n=>n.dataset.inspectStatus));
assert.equal(panel.dataset.skillFilter,"passive");
renderUnitDetails({...target,id:"someone"});
assert.equal(filters()[0]["aria-pressed"],"true");
assert.equal(state.selectedActionCode,"attack");
assert.deepEqual(state.stagedPayload,{target_unit_id:target.id});
""")

    def test_trait_clauses_are_visible_inline_and_skills_keep_their_filters(self):
        self.run_js("""
target.skills[0].timing = "active";
target.raw_skill_text = target.skills[0].source_fragment;
target.traits = [{name:"灰烬", source_fragment:"开局 3 点", description:"获得计数点"},
                 {name:"飞行", source_fragment:"飞行", description:"移动时无视其他单位"}];
target.raw_trait_text = "开局 3 点；每回合 +1；飞行";
renderUnitDetails(target,{describe:skill=>({name:skill.name,original:"缩写",timing:"速度1"})});
const note = name => panel.all.find(n=>n.dataset.note===name);
assert(byClass("unit-details-skill").text.includes("巨大化（扩大一圈）"));
assert(!panel.text.includes("缩写"));
const traits = () => panel.all.filter(n=>n.className==="unit-details-trait").map(n=>n.children[1].text.trim());
assert.deepEqual(traits(),["开局 3 点","每回合 +1","飞行"]);
assert(!note("trait-0") && !panel.text.includes("获得计数点"));
assert(!panel.text.includes("移动时无视其他单位"));
assert(!note("技能").open);
assert(!note("特性"));
renderUnitDetails({...target,hp:0.25});
assert.equal(panel.text.split("每回合 +1").length,2);
renderUnitDetails({...target,traits:[target.traits[0]],raw_trait_text:"开局 3 点；每回合 +1；上限 3 点"});
assert.deepEqual(traits(),["开局 3 点","每回合 +1","上限 3 点"]);
assert.equal(panel.text.split("开局 3 点").length,2);
""")

    def test_trait_source_boundaries_and_extra_traits_in_both_readers(self):
        self.run_js("""
const eagle = {...target, raw_trait_text:"飞行；弧形攻击；此单位；每回合少移动的格数加到速上；速最高9；移动后重置速",
  traits:[{name:"飞行",source_fragment:"飞行",description:"移动时无视其他单位。"},
    {name:"弧形攻击",source_fragment:"弧形攻击"},
    {name:"鹰蓄速",source_fragment:"每回合少移动的格数加到速上",description:"缩写"},
    {name:"临时特性",description:"只在本回合生效。"}]};
const before = structuredClone(eagle);
for (const container of [panel, new Element("div")]) {
  renderUnitDetails(eagle,{embeddedPanel:container===panel ? null : container});
  const rows = container.all.filter(n=>n.className==="unit-details-trait");
  const expected = [...eagle.raw_trait_text.split("；"),"只在本回合生效。"];
  assert.deepEqual(rows.map(row=>row.firstElementChild.textContent),expected.map((_,i)=>"特性"+(i+1)));
  assert.deepEqual(rows.map(row=>row.dataset.traitNumber),expected.map((_,i)=>String(i+1)));
  assert.deepEqual(rows.map(row=>row.children[1].text.trim()),expected);
  assert(!container.text.includes("鹰蓄速") && !container.text.includes("临时特性"));
  assert(!container.text.includes("缩写"));
  assert(!rows.some(row=>row.all.some(n=>n.tag==="details")));
}
assert.deepEqual(eagle,before);
renderUnitDetails({...target,raw_trait_text:"占2*2；飞行；仅技能伤害-1；圣域中移动次数+1",
  traits:[eagle.traits[0],{name:"圣域机动",source_fragment:"圣域中移动次数+1"}]});
const rows = panel.all.filter(n=>n.className==="unit-details-trait");
assert.deepEqual(rows.map(r=>r.dataset.traitNumber),["1","2","3","4"]);
assert.deepEqual(rows.map(r=>r.children[1].text.trim()),["占2*2","飞行","仅技能伤害-1","圣域中移动次数+1"]);
assert(!panel.text.includes("圣域机动"));
""")

    def test_numbered_originals_match_catalog_and_borrowing_with_live_revivals(self):
        self.run_js("""
const {traitLines} = await import("./static/tactical/trait-text.js");
const {unitChoice} = await import("./static/tactical/choice-info.js");
const raw = "自然回复；本回合不得重复攻击";
const mage = {...target, raw_trait_text:raw, traits:[
  {name:"自然回复", source_fragment:"自然回复", description:"回血回魔"},
  {name:"奇迹防线", source_fragment:"本回合不得重复攻击"},
  {name:"临时飞行", description:"移动时无视其他单位。"},
]};
const lines = traitLines(mage);
assert.deepEqual(lines.slice(0,2),traitLines({raw_trait_text:raw,trait_sources:raw.split("；")}));
assert.deepEqual(unitChoice(mage).traits.map(t=>[t.name,t.description]),lines);
renderUnitDetails(mage);
assert(!panel.text.includes("奇迹防线") && !panel.text.includes("临时飞行"));
assert(panel.text.includes("特性3") && panel.text.includes("移动时无视其他单位。"));
state.heroes = [{code:"excel_r146", raw_trait_text:raw, trait_sources:raw.split("；")}];
const cleansed = {...mage,hero_code:"excel_r146",traits:[{kind:"trait",name:"飞行",source_text:"飞行"}]};
assert.deepEqual(traitLines(cleansed),[["特性3","飞行"]]);
assert.deepEqual(traitLines({...cleansed,traits:[]}),[["特性","无"]]);
assert.deepEqual(traitLines({...cleansed,traits:[mage.traits[1]]}),[["特性2","本回合不得重复攻击"]]);
assert.deepEqual(traitLines({raw_trait_text:"飞行;结伴（一回合一次；瞬移）；回魔"}),
  [["特性1","飞行"],["特性2","结伴（一回合一次；瞬移）"],["特性3","回魔"]]);
renderUnitDetails({...target, traits:[{name:"内部名称",description:"可以复活",revivals:2,revivals_remaining:9}]});
assert(panel.text.includes("特性1") && panel.text.includes("复活 2/11") && !panel.text.includes("内部名称"));
""")

    def test_card_rows_survive_nonselectable_linked_removed_and_returned_traits(self):
        self.run_js("""
const {traitLines,traitReadout} = await import("./static/tactical/trait-text.js");
const {unitChoice} = await import("./static/tactical/choice-info.js");
const sources = ["占2*2","按最高守计算攻","按最高攻计算守","每个回合结束后血变满"];
const pair = {name:"镜像能力",trait_number:2,trait_numbers:[2,3],trait_label:"特性2、3"};
const end = {name:"自动回复",trait_number:4};
const unit = {...target, raw_trait_text:sources.join("；"), trait_sources:sources, traits:[end,pair]};
const rows = traitReadout(unit).rows;
assert.deepEqual(rows.map(r=>r.trait),[undefined,pair,pair,end]);
assert.deepEqual(traitLines(unit),sources.map((s,i)=>["特性"+(i+1),s]));
assert.deepEqual(traitLines(unit),traitLines({trait_sources:sources}));
const removed = {...unit, traits:[end], trait_sources:[sources[0],"","",sources[3]]};
assert.deepEqual(unitChoice(removed).traits.map(t=>t.name),["特性1","特性4"]);
renderUnitDetails(removed);
const visible = panel.all.filter(n=>n.className==="unit-details-trait");
assert.deepEqual(visible.map(row=>row.dataset.traitNumber),["1","4"]);
assert(visible[1].text.includes(sources[3]));
""")

    def test_point_strip_uses_live_counts_and_keeps_separate_sources(self):
        self.run_js(r"""
const {publicEffects} = await import("./static/tactical/unit-status.js");
const {pointTotals} = await import("./static/tactical/unit-points.js");
const point = (name, short, value, limit, source) => ({name, source, counter:{name, short, value, limit}});
target.mana_points = 2.5;
target.status_effects = [
  point("魔力点","魔点",2.5,5,"蓄力"),
  point("抹杀计数点","抹杀",2,undefined,"甲"),
  point("抹杀计数点","抹杀",1,undefined,"乙"),
];
const before = structuredClone(target);
renderUnitDetails(target);
assert.equal(byClass("point-strip").childElementCount, 2);
assert.match(byClass("point-strip").text, /魔力点\s*2.5 \/ 5/);
assert.match(byClass("point-strip").text, /抹杀计数点\s*合计 3/);
assert.equal(byClass("point-balance").dataset.inspectCounter, "魔力点");
assert(panel.text.includes("来源 · 甲") && panel.text.includes("来源 · 乙"));
assert.deepEqual(publicEffects(target).map(e=>e.text), ["魔点 2.5","抹杀 2","抹杀 1"]);
assert.deepEqual(target,before);
assert.equal(state.selectedActionCode,"attack");
const marks = [point("杏村追击记号","追击",1,2,"甲"), point("杏村追击记号","追击",2,2,"乙")];
assert.deepEqual(pointTotals(marks), [{name:"杏村追击记号",short:"追击",sources:2,value:3}]);
target.mana_points = 0;
target.status_effects = [point("魔力点","魔点",0,5,"蓄力")];
renderUnitDetails(target);
assert.match(byClass("point-strip").text, /0 \/ 5/);
assert(!panel.text.includes("抹杀计数点"));
renderUnitDetails({...target,status_effects:[]});
assert(!byClass("point-strip"));
assert.deepEqual(publicEffects({mana_points:1.5}).map(e=>e.text), ["魔点 1.5"]);
""")

    def test_live_updates_keep_notes_and_legacy_snapshots_do_not_invent_a_source(self):
        self.run_js("""
renderUnitDetails(target);
const first = panel.firstElementChild;
panel.querySelectorAll("details")[0].open = true;
panel.scrollTop = 80;
renderUnitDetails(structuredClone(target));
assert.equal(panel.firstElementChild, first);
target.hp = 0.5;
renderUnitDetails(target);
assert.equal(panel.scrollTop, 80);
assert.equal(panel.querySelectorAll("details[open]").length, 1);
assert(panel.text.includes("0.5 / 1"));
renderUnitDetails({...actor, name:"长弓", statuses:["魔免"], raw_skill_text:"弓术", raw_trait_text:"瞄准",
  unbounded_mana:true, mana:6, banished:true, banish_turns_remaining:2});
assert.equal(panel.scrollTop, 0);
for (const text of ["魔免", "弓术", "瞄准", "6 / ∞", "消失"]) assert(panel.text.includes(text));
assert(!panel.text.includes("来源") && !panel.text.includes("岩兵"));
""")
