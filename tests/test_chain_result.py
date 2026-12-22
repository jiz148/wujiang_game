"""Public receipts and observed balance changes after a reaction window."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class ChainResultTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from "node:assert/strict";
import {chainResult} from "./static/tactical/chain-result.js";
import {resolutionGroups} from "./static/tactical/chain-order.js";

const hit = {actor_id:"foe", display_name:"普攻", action_type:"attack", kind:"attack", target_unit_ids:["tank"]};
const shield = {actor_id:"tank", display_name:"盾击", action_code:"shield_bash", action_type:"reaction_skill", kind:"skill"};
const protect = {actor_id:"ally", display_name:"光墙", action_type:"reaction_skill", kind:"skill"};
const defense = {...hit, kind:"defense", action_type:"defense", defense_reason:"shield"};
const source = { ...hit, payload:{declaration_id:"one"} };
const opening = {turn_number:3, logs:["等待响应"], pending_chain:{queued_action:source},
  units:[{id:"foe",name:"岩石兵",hp:1,mana:4},{id:"tank",name:"巨盾剑士",hp:1,mana:4},
    {id:"ally",name:"吉娜",hp:1,mana:5}]};
const middle = structuredClone(opening);
middle.units[1].mana -= 0.5;
middle.pending_chain.current_unit_id = "ally";
const after = structuredClone(middle);
after.units[2].mana -= 1;
after.pending_chain = null;
const observe = (a,b,events) => chainResult(a,b,events,resolutionGroups(events),1);
""" + checks],
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            text=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_public_prepaid_balances_and_actual_blocker(self):
        self.run_js("""
const before = structuredClone([opening,middle,after]);
assert.equal(observe(opening,middle,[]),null);
assert.equal(observe(middle,middle,[]),null);
const result = observe(middle,after,[protect,shield,hit,defense]);
assert.equal(result.title,"巨盾剑士 · 护盾抵挡");
assert.deepEqual(result.steps.map(step=>step.action),["光墙","盾击","普攻"]);
assert.deepEqual(result.rows.map(r=>r.text),["护盾抵挡 · 血量未变 · 魔 −0.5","魔 −1"]);
assert.deepEqual([opening,middle,after],before);
""")

    def test_shield_bash_only_with_new_unambiguous_log_receipt(self):
        self.run_js("""
const block = "巨盾剑士 的盾击挡下下一次伤害。";
after.logs.push(block);
const events = [shield,hit];
assert.match(observe(opening,after,events).title,/盾击抵挡/);
opening.logs.push(block);
assert.doesNotMatch(observe(opening,after,events).title,/盾击抵挡/);
after.logs.push(block);
after.units.push({id:"twin",name:"巨盾剑士"});
assert.doesNotMatch(observe(opening,after,events).title,/盾击抵挡/);
""")

    def test_effect_window_targets_and_hidden_units(self):
        self.run_js("""
const area = {...hit, kind:"skill", action_type:"skill_effect",display_name:"无影拳",target_unit_ids:["tank","ally","hidden"]};
opening.pending_chain.queued_action = {...area,reaction_target_unit_ids:["tank","ally","hidden"]};
const events = [protect,area,{...defense,display_name:"无影拳",target_unit_ids:area.target_unit_ids}];
const result = observe(opening,after,events);
assert.equal(result.title,"无影拳 · 2 人护盾抵挡");
assert.deepEqual(result.steps.map(step=>step.action),["光墙","无影拳"]);
assert.deepEqual(result.rows.map(r=>r.id),["tank","ally"]);
opening.pending_chain.queued_action.reaction_target_unit_ids = [];
assert.equal(observe(opening,after,[protect,area]).title,"无影拳");
""")

    def test_mixed_frames_do_not_borrow_later_results(self):
        self.run_js("""
after.units[1].hp = 0.25;
const result = observe(opening,after,[shield,hit,{kind:"move",action_type:"move"},defense]);
assert.equal(result.title,"普攻");
assert.deepEqual(result.rows,[]);
assert.equal(observe(opening,after,[shield]),null);
assert.equal(observe(opening,after,[hit]).title,"巨盾剑士 · 血 −0.75");
assert.equal(observe(after,after,[hit]),null);
""")

    def test_breakdown_uses_resolved_hits_even_if_the_turn_advanced(self):
        self.run_js("""
after.turn_number++;
const receipt = {target_id:"tank",attack:6,defense:3,base:1,actual:.75};
const hitWithReceipts = {...hit,metadata:{hits:[receipt,{...receipt,target_id:"unseen"}]}};
const result = observe(opening,after,[protect,hitWithReceipts,{...defense,defense_reason:"shield_break"}]);
assert.equal(result.title,"巨盾剑士 · 破盾 · 实伤 0.75");
assert.deepEqual(result.rows.map(row => row.id), ["tank"]);
assert.match(result.rows[0].details[0],/贯穿并打碎 1 层/);
assert.match(result.rows[0].details[1],/攻 6 对守 3 → 1 → 实伤 0.75/);
const guard = observe(opening,after,[protect,hit,defense]);
assert.match(guard.rows[0].details[0],/消耗 1 层盾/);
assert.doesNotMatch(guard.title,/实伤/);
""")

    def test_spending_does_not_carry_to_another_declaration(self):
        self.run_js("""
observe(opening,middle,[]);
const next = structuredClone(middle);
next.pending_chain.queued_action.payload.declaration_id = "two";
const result = observe(next,after,[protect,hit]);
assert.equal(result.rows[0].text,"血量未变");
""")
