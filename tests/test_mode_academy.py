"""Play both local tutorials, then replay their choices through the room rules."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.heroes.registry import list_heroes
from wujiang.tactical.rooms.autochess import AutoChessState, chess_timeout_result, hero_catalog, hero_cost
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError
from wujiang.tactical.rooms.synergy import synergy_counts


PLAY = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import { state } from "./static/core/state.js";
import { renderModeAcademy } from "./static/tactical/mode-academy.js";
class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.events = {};
    this.dataset = {};
    this.className = this.textContent = "";
    this.classList = {
      contains: cls => this.className.split(" ").includes(cls),
      add: (...cls) => { this.className += " " + cls.join(" "); },
      remove: cls => { this.className = this.className.replace(cls, ""); }
    };
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  get firstElementChild() { return this.children[0]; }
  contains(n) { return this.all.includes(n); }
  setAttribute() {}
  addEventListener(name, fn) { this.events[name] = fn; }
  get all() { return [this, ...this.children.flatMap(c => c.all || [])]; }
  click() { assert(!this.disabled, this.textContent); this.events.click(); }
  reveal() { this.open = true; this.events.toggle({currentTarget:this}); }
}
globalThis.document = {createElement: tag => new Element(tag)};
const host = new Element("div");
const find = fn => host.all.find(fn);
const byClass = name => host.all.filter(n => n.className.split(" ").includes("ma-" + name));
const key = id => find(n => n.dataset.focus === id);
const guided = n => n.classList.contains("ma-next");
const prompt = () => byClass("coach")[0].textContent;
const press = text => find(n => n.tag === "button" && n.textContent === text).click();
const confirm = () => byClass("decision")[0].children[1];
const choose = code => { key(code).click(); confirm().click(); };
const record = {};
let completed = 0, exited = 0;
const open = mode => renderModeAcademy(host, mode, {
  onComplete: () => completed++, onBack: () => exited++
});
state.heroes = [];
open("bp");
press("返回教学");
assert.equal(exited, 1);
const source = fs.readFileSync(0, "utf8");
state.heroes = JSON.parse(source);
const codeOf = name => state.heroes.find(h => h.name === name).code;
const track = () => byClass("step").map(n => {
  const [label, name] = n.children.map(c => c.textContent);
  return [label.endsWith("禁") ? "ban" : "pick", label.startsWith("我方") ? 1 : 2, codeOf(name)];
});
const before = JSON.stringify(state);
open("bp");
const exchange = byClass("dialogue")[0];
assert.deepEqual(exchange.children.filter(el => el.tag === "b").map(el => el.textContent), ["战棋教官"]);
assert.match(prompt(), /先禁两人.*火葬者/);
exchange.click();
assert(guided(key("fire_funeral")));
assert.equal(key("fire_funeral").children[2].textContent, "推荐");
assert.match(byClass("preview")[0].firstElementChild.textContent, /先点/);
key("excel_r068").events.mouseenter();
assert.match(byClass("preview")[0].firstElementChild.textContent, /仅预览/);
assert.equal(confirm().disabled, true);
choose("excel_r188");
assert.equal(byClass("dialogue")[0], exchange);
assert.match(prompt(), /已禁用光道.*再禁一人/);
key("excel_r036").click();
assert(confirm().disabled);
assert.match(prompt(), /最后一名/);
press("撤销");
choose("fire_funeral");
assert(!guided(key("excel_r188")));
assert(guided(key("excel_r049")));
choose("excel_r068");
assert.match(prompt(), /蓝方自动禁.*、禁/);
assert(key("fire_funeral").disabled);
assert(guided(key("excel_r188")) && guided(key("excel_r036")));
key("excel_r188").click();
assert.equal(key("excel_r188").children[2].textContent, "已点选");
assert(!confirm().disabled);
const details = byClass("details")[0];
assert(guided(details.firstElementChild));
details.reveal();
assert(guided(confirm()));
assert.equal(find(n => n.tag === "mark").textContent, "光墙");
assert.match(prompt(), /费 1 魔.*确认选取/);
const preview = byClass("preview")[0].firstElementChild;
key("excel_r036").events.mouseenter();
key("excel_r188").events.blur();
assert.equal(byClass("preview")[0].firstElementChild, preview);
confirm().click();
record.tier = track();
press("练习沙盒 BP");
assert.match(prompt(), /蓝方只剩 2 点/);
key("bard").click();
assert(confirm().disabled);
choose("excel_r158");
key("element_hunter").click();
assert(confirm().disabled);
assert.match(byClass("preview")[0].firstElementChild.textContent, /不可确认/);
assert.match(prompt(), /超过红方剩余/);
choose("elite_soldier");
assert.match(prompt(), /14 \/ 15 点/);
record.sandbox = track();
press("分配控制权");
const ai = find(n => n.type === "checkbox");
assert(ai.checked);
ai.checked = false;
ai.events.change();
press("撤销");
const resetAI = find(n => n.type === "checkbox");
assert(resetAI.checked);
resetAI.checked = false;
resetAI.events.change();
press("完成练习");
assert.equal(completed, 1);

open("autochess");
const offers = () => byClass("offer").map(row => [
  codeOf(row.firstElementChild.firstElementChild.textContent),
  Number(row.children[1].textContent.split(" ")[1])
]);
record.start = offers();
const card = byClass("offer")[0].firstElementChild;
assert(guided(card.firstElementChild));
card.reveal();
assert(guided(key("buy0")));
assert.match(prompt(), /数值.*范 2.*购买 1 金/);
key("buy2").click();
assert.match(prompt(), /撤销/);
press("重练本节");
key("buy0").click();
assert(guided(byClass("grid")[0]));
assert.match(prompt(), /花了 1 金.*还剩 9 金.*左四列/);
key("buy4").click();
assert.match(prompt(), /2 星.*本局 \+1/);
assert(guided(byClass("stats")[0]));
byClass("stats")[0].children[1].click();
assert.match(prompt(), /守 2 → 3/);
key("tile12").click();
assert.match(prompt(), /用了 1 点.*5 点/);
key("buy1").click();
key("tile41").click();
key("buy3").click();
key("tile73").click();
assert.match(prompt(), /3 名机甲.*炮塔/);
assert.equal(byClass("stat")[1].children[1].textContent, "6 / 6");
press("确认备战");
record.next = offers();
assert.match(prompt(), /17 金预设.*升至 2 级/);
key("buy1").click();
key("tile51").click();
assert.match(prompt(), /预算不足/);
press("升至 2 级 · 4 金");
key("tile51").click();
assert.deepEqual(byClass("stat").map(n => n.children[1].textContent), ["10", "9 / 9", "3 / 3", "+1", "4"]);
press("确认备战");
const formula = () => byClass("formula")[0].firstElementChild.textContent;
press("数单位");
assert.match(formula(), /1 \+ 2 = 3/);
press("扣血");
assert.match(formula(), /30 血 → 28 血/);
press("开店");
assert.match(formula(), /10 \+ 7 \+ 1 = 18 金/);
press("扣 3 血");
assert.match(prompt(), /扣 3 血.*存活数减/);
press("扣 2 血");
assert.match(prompt(), /扣了 2 血.*28 血.*7 金/);
press("18 金");
assert.match(prompt(), /18 金.*1 金利息/);
press("完成练习");
assert.equal(completed, 2);
assert.equal(JSON.stringify(state), before);
console.log(JSON.stringify(record));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class ModeAcademyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", PLAY],
            input=json.dumps(list_heroes(), ensure_ascii=False),
            cwd=ROOT, encoding="utf-8", capture_output=True, timeout=30,
        )
        if result.returncode:
            raise AssertionError(result.stderr)
        cls.record = json.loads(result.stdout)

    def test_drafts_match_room_order_and_caps(self):
        opening = ["excel_r030", "excel_r068", "excel_r114", "excel_r126",
                   "excel_r188", "fire_funeral", "excel_r049", "ellie"]
        for mode in ("tier", "full"):
            room = GameRoom("QA9999", mode="bp")
            room.status = "bp"
            room.bp_team_size = 3
            room.bp_first_pick_team = 1
            room.bp_format = mode
            room.bp_tier_plan = [dict(starter=1, bans=2, picks=1, level=5)]
            actions = self.record["tier"] if mode == "tier" else [
                [*turn, code] for turn, code in zip(room._bp_sequence(), opening)
            ] + self.record["sandbox"]
            self.assertEqual(room._bp_sequence(), [(kind, side) for kind, side, code in actions])
            for kind, side, code in actions:
                self.assertIsNone(room._bp_choice_error(kind, side, code), code)
                room._commit_bp_choice(kind, side, code, room.seats[side])
            if mode == "full":
                self.assertEqual(room._bp_level_cap(), 15)
                self.assertEqual([room._bp_total_level(i) for i in (1, 2)], [14, 15])

    def test_shop_matches_gold_deployment_and_synergy(self):
        chess = AutoChessState(4, seed=4)
        chess.start()
        player = chess.players[1]
        catalog = hero_catalog()
        for code, price in self.record["start"] + self.record["next"]:
            self.assertEqual(hero_cost(catalog[code]["level"]), price, code)
        player.shop = [code for code, _ in self.record["start"]]
        for slot in (0, 4, 1, 3):
            chess.buy(1, slot)
        chess.choose_upgrade(1, player.pieces[0].id, "defense")
        for piece, (x, y) in zip(player.pieces, [(2, 1), (1, 4), (3, 7)]):
            chess.place(1, piece.id, x, y)
        self.assertEqual(player.gold, 3)
        self.assertEqual(player.pieces[0].star, 2)
        counts = synergy_counts(player.fielded(), catalog)
        self.assertEqual({s["name"] for s in counts if s["tier"]}, {"机甲", "雷"})
        player.gold = 17
        player.shop = [code for code, _ in self.record["next"]]
        chess.buy(1, 1)
        with self.assertRaises(RoomError):
            chess.place(1, player.pieces[-1].id, 1, 5)
        chess.level_up(1)
        chess.place(1, player.pieces[-1].id, 1, 5)
        self.assertEqual(player.gold, 10)
        self.assertEqual(player.gold + chess.config.base_income + player.gold // chess.config.interest_step, 18)
        self.assertEqual(chess.config.battle_round_limit, 30)

    def test_settlement_walkthrough_matches_round_limit_and_next_shop(self):
        chess = AutoChessState(4, seed=4)
        chess.start()
        match = chess.matches[0]
        player = chess.players[match.left]
        self.assertEqual((player.health, player.gold), (30, 10))
        units = [SimpleNamespace(player_id=side, alive=True, position=(index, 0), banished=False,
                                 is_summon=index > 1, current_hp=1, max_health=1)
                 for index, side in enumerate([1, 2, 2, 2])]
        battle = SimpleNamespace(cleanup_dead_units=lambda: None, all_units=lambda: units,
                                 summary_events=[], chess_tie_winner=2)
        for pairing in chess.matches:
            pairing.result = chess_timeout_result(battle)
        self.assertEqual((match.result["winner"], match.result["damage"]), (2, 2))
        chess._finish_round()
        self.assertEqual((player.health, player.gold), (28, 18))
        units[2].banished = True
        units[3].position = None
        tie = chess_timeout_result(battle)
        self.assertEqual((tie["criterion"], tie["winner"], tie["damage"]), ("seeded_coin", 2, 1))


if __name__ == "__main__":
    unittest.main()
