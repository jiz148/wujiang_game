"""BP catalog data, availability, and local comparison state."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class BpPoolTests(unittest.TestCase):
    def test_skill_costs_preserve_fixed_dynamic_and_target_dependent_values(self):
        from wujiang.tactical.heroes.registry import create_hero, list_heroes
        from wujiang.tactical.rooms.autochess import _hero_preview

        rows = {h["code"]: h for h in list_heroes()}
        for code in ("ellie", "excel_r062", "excel_r306"):
            row = rows[code]
            hero = create_hero(code, 1)
            self.assertEqual(list(row["skill_costs"]), [skill.name for skill in hero.skills])
            self.assertEqual(row["stats"], hero.base_stats.to_dict())
            self.assertEqual(row["raw_skill_text"], hero.raw_skill_text)
            self.assertNotIn("skills", row)
            self.assertEqual(_hero_preview(row)["stats"], row["stats"])
        self.assertEqual(rows["ellie"]["skill_costs"]["魔墙"], "费 1 魔/目标")
        self.assertEqual(rows["ellie"]["skill_costs"]["吸魔"], 0)
        self.assertIsNone(rows["excel_r062"]["skill_costs"]["炎巨人"])
        self.assertEqual(rows["excel_r306"]["skill_costs"]["残影"], 0.5)
        self.assertEqual(rows["excel_r306"]["skill_costs"]["电子风暴"], "所选直线移动格数n")

    @unittest.skipUnless(shutil.which("node"), "requires Node for frontend events")
    def test_pool_membership_search_and_comparison_follow_room_and_step(self):
        script = r"""
import assert from "node:assert/strict";
import { state } from "./static/core/state.js";
function node() {
  return {dataset:{}, children:[], classList:{add(){},toggle(){}},
    append(...items){this.children.push(...items);},
    replaceChildren(...items){this.children = items;},
    setAttribute(key, value){this[key] = value;},
    addEventListener(name, fn){this[name] = fn;}, focus(){}};
}
const panel = node();
globalThis.window = {addEventListener(){}, setInterval(){}};
globalThis.document = {addEventListener(){}, createElement:node, querySelector:()=>null,
  getElementById:id => id === "bp-panel" ? panel : null};
const { renderBpPanel } = await import("./static/tactical/bp-ui.js");
function walk(n) {return [n, ...(n.children || []).flatMap(walk)];}
function byClass(c) {return walk(panel).filter(n=>n.className?.split(" ").includes("bp-"+c));}
function one(c) {return byClass(c)[0];}
function visible() {return byClass("cell").filter(n=>!n.hidden).map(n=>n.dataset.code).sort().join();}
function text(n) {return walk(n).map(child=>child.textContent || "").join(" ");}
function search(q) {one("search").value=q; one("search").input();}
state.heroes = [
  {code:"a",name:"甲。风",role:"法师",level:5,skill_costs:{浮空:null,闪烁:0.5},
    stats:{attack:5,defense:0,attack_range:2,speed:4,mana:3},raw_skill_text:"闪烁（位移）",raw_trait_text:"疾风"},
  {code:"b",name:"乙",role:"剑士",level:5,skill_costs:{盾:"费 1 魔/目标"}},
  {code:"c",name:"丙",role:"法师",level:6},
  {code:"d",name:"丁",level:5},
  {code:"e",name:"戊",level:5}
];
const bp = {phase:"draft", draft_id:"game-1", format:"tier", step_index:0, step_count:6, current_kind:"ban",
  rates:{overall:{a:{available:10,picks:4,wins:3},b:{available:6,picks:1,wins:0}},personal:{}},
  current_team_id:1, captains:{1:1,2:2}, current_level:5, legal_levels:[5],
  hero_pool_codes:["a","b","c","d"], actions:[{hero_code:"d",kind:"pick",team_id:2}]};
state.room = {mode:"bp", status:"bp", room_id:"FIRST", viewer_player_id:1, bp};
renderBpPanel();
assert.equal(visible(),"a,b");
const cell = code => byClass("cell").find(n => n.dataset.code === code);
assert.equal(cell("a").dataset.profile,"法师 · 胜率 75.0%");
assert.equal(cell("b").dataset.profile,"剑士 · 胜率 0.0%");
assert.equal(cell("c").dataset.profile,"法师 · 胜率 —");
cell("a").mouseenter();
assert.match(text(one("profile-head")),/预览/);
assert.match(text(one("hero-raw")),/闪烁（位移）.*疾风/);
assert.ok(one("commit").disabled);
cell("a").mouseleave();
search("戊"); assert.match(text(one("search-empty")),/不在本局/);
search("丙"); assert.equal(visible(),""); one("search-show").click(); assert.equal(visible(),"c");
byClass("cell").find(n=>n.dataset.code==="c").click();
assert.ok(one("commit").disabled);
one("pool-current").click();
search("甲风 法师 闪烁"); assert.equal(visible(),"a");
byClass("cell").find(n=>n.dataset.code==="a").click();
assert.match(text(one("profile-head")),/已选中/);
assert.ok(walk(one("decision")).includes(one("commit")));
assert.ok(!walk(one("phase")).includes(one("commit")));
assert.match(text(one("overview")),/依情况.*0.5魔/);
assert.match(text(one("hero-raw")),/闪烁（位移）.*疾风/);
assert.equal(one("profile-more")["aria-expanded"],"true");
assert.deepEqual(one("base-stats").children.map(s=>text(s).trim()),["攻 5","守 0","速 4","范 2","魔 3"]);
assert.match(text(one("hero-rates")),/选取率 40.0%.*胜率 75.0%/);
one("profile-more").click();
assert.equal(one("profile-more")["aria-expanded"],"false");
assert.equal(byClass("hero-raw").length,0);
one("profile-more").click();
one("pin").click();
search("乙"); assert.ok(one("commit").disabled);
byClass("cell").find(n=>n.dataset.code==="b").click();
one("pin").click();
assert.equal(byClass("comparison").length,2);
assert.ok(byClass("base-stats").every(row => row.children.map(s=>s.children[0].textContent).join("")==="攻守速范魔"));
assert.match(text(byClass("comparison")[1]),/费 1 魔\/目标/);
assert.equal(one("commit").textContent,"确认禁用 乙");
const before = one("commit");
renderBpPanel(); assert.equal(one("commit"),before);
bp.rates={overall:{}};
renderBpPanel();
assert.equal(one("search").value,"乙");
assert.equal(byClass("comparison").length,2);
assert.equal(one("commit").textContent,"确认禁用 乙");
bp.current_team_id=2; bp.step_index++;
renderBpPanel();
assert.equal(byClass("comparison").length,2);
assert.equal(one("search").value,"乙");
assert.ok(one("commit").hidden);
one("compare-close").click();
bp.current_kind="pick"; bp.current_team_id=1; bp.allow_same_hero=true; bp.step_index++;
renderBpPanel();
assert.equal(visible(),"b");
assert.match(text(one("profile-head")),/预览.*乙/);
assert.ok(one("commit").disabled);
assert.equal(cell("b")["aria-pressed"],"false");
search("不存在"); one("search-clear").click();
// Even an older payload advertising duplicate picks cannot restore a claimed hero.
assert.equal(visible(),"a,b");
search("丁"); one("search-show").click();
byClass("cell").find(n=>n.dataset.code==="d").click();
assert.ok(one("commit").disabled);
bp.draft_id="game-2";
renderBpPanel();
assert.equal(byClass("compare-open").length,0);
assert.equal(byClass("unpin").length,0);
assert.equal(one("search").value,"");
assert.ok(one("commit").disabled);
const sent = [];
state.playerToken = "isolated";
// The pending mock never settles. Don't keep Node alive for the network timeout.
globalThis.setTimeout = () => 0;
globalThis.fetch = (url, options) => {
  sent.push([url,JSON.parse(options.body)]);
  return new Promise(()=>{});
};
cell("b").click();
one("commit").click();
one("commit").click();
assert.deepEqual(sent, [["/api/rooms/bp/choose", {
  room_id:"FIRST", player_token:"isolated", hero_code:"b", draft_id:"game-2",
  step_index:2, kind:"pick", participant_id:1
}]]);
"""
        result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                                capture_output=True, encoding="utf-8", timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
