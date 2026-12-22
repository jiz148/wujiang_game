"""Player chain prompts use the latest seat, preview and public resolution order."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class ChainResponseTests(unittest.TestCase):
    def run_js(self, checks):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from "node:assert/strict";
import { state } from "./static/core/state.js";
import { expectedOrder, chainKey, resolutionGroups } from "./static/tactical/chain-order.js";
import { visibleChain, friendlyFire } from "./static/tactical/chain-response.js";
import { canCompleteTargetSelection as ready } from "./static/tactical/targeting.js";
import { selectedAction } from "./static/tactical/vfx.js";
const unit = (id, x, team = 1) => ({id, name:id, position:{x,y:2}, player_id:team, statuses:[]});
const defender = unit("defender", 2), ally = unit("ally", 3), enemy = unit("enemy", 1, 2);
const queued = {actor_id:enemy.id, display_name:"普攻", target_unit_ids:[defender.id]};
const chain = {queued_action:queued, current_unit_id:ally.id, pending_reactor_ids:[ally.id],
  chosen_reactions:[{actor_id:defender.id, display_name:"盾击"}]};
const action = {unit_id:ally.id, action_code:"protect", action_name:"保护",
  action_type:"skill", preview:{requires_target:false}};
state.screen = "battle";
state.room = {viewer_team_id:1, viewer_player_id:3, active_seat_id:3};
state.battle = {board:{width:10,height:10}, units:[defender,ally,enemy], input_player:1,
  pending_chain:chain, active_units:[{unit_id:ally.id, reactions:{actions:[action]}}]};
state.selectedUnitId = ally.id;
state.selectedActionCode = action.action_code;
""" + checks],
            cwd=Path(__file__).resolve().parents[1],
            timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_one_seat_and_live_action_only(self):
        self.run_js("""
assert.equal(visibleChain(), chain);
assert(ready());
const key = chainKey(state.battle);
assert.equal(chainKey(structuredClone(state.battle)), key);
state.room.active_seat_id = 1;
assert(!ready());
state.room.active_seat_id = 3;
state.room.viewer_ai_takeover = true;
assert(!ready());
state.room.viewer_ai_takeover = false;
state.battle.pending_damage_choice = {prompt_id:"interrupt"};
assert(!ready());
assert(!visibleChain());
delete state.battle.pending_damage_choice;
chain.current_unit_id = defender.id;
assert.notEqual(chainKey(state.battle), key);
assert(!ready());
chain.current_unit_id = ally.id;
assert(ready());
state.battle.active_units = [];
assert(!selectedAction());
assert(!ready());
""")

    def test_original_attack_and_paid_mana_follow_source_across_responses(self):
        self.run_js("""
const {chainSourceStats} = await import("./static/tactical/chain-targets.js");
Object.assign(enemy, {stats:{attack:3},mana:4.5,max_mana:5});
Object.assign(defender, {stats:{attack:2,defense:1},mana:2,max_mana:2});
Object.assign(queued, {action_type:"skill",display_name:"神风",payload:{declared_source_attack:4}});
const read = () => chainSourceStats(visibleChain().queued_action);
assert.deepEqual(read(),{attack:"4",mana:"4.5/5"});
chain.current_unit_id = defender.id;
state.selectedUnitId = defender.id;
state.stagedPayload = {chainTarget:{target_unit_id:ally.id}};
assert.deepEqual(read(),{attack:"4",mana:"4.5/5"});
enemy.mana = 0;
queued.action_type = "attack";
queued.payload.declared_source_attack = 0;
assert.deepEqual(read(),{attack:"0",mana:"0/5"});
delete queued.payload.declared_source_attack;
enemy.unbounded_mana = true;
assert.deepEqual(read(),{attack:"3",mana:"0/∞"});
queued.payload.declared_source_attack = 4;
queued.actor_id = "hidden";
assert.equal(read(),null);
queued.actor_id = null;
assert.equal(read(),null);
""")

    def test_hit_recipients_are_distinct_from_reactors_and_staged_choices(self):
        self.run_js("""
const {chainTargets, targetMarks} = await import("./static/tactical/chain-targets.js");
state.stagedPayload = {chainTarget:{target_unit_id:enemy.id}};
assert.deepEqual(chainTargets(queued),[defender]);
queued.target_unit_ids.push(ally.id);
queued.reaction_target_unit_ids = [defender.id,"unseen",defender.id];
assert.deepEqual(chainTargets(queued),[defender]);
queued.reaction_target_unit_ids = [];
assert.deepEqual(chainTargets(queued),[]);
queued.reaction_target_unit_ids = [ally.id,defender.id];
assert.deepEqual(chainTargets(queued),[ally,defender]);
Object.assign(defender, {shields:1, temporary_shields:1,dodge_charges:1,
  status_effects:[{name:"护盾", flags:["total_shields"]},{name:"回避",flags:["dodge_charges"]},
    {name:"钻地", flags:["magic_immunity","physical_immunity"]},{name:"迟缓",count:2},
    {counter:{name:"计数点",short:"标记",value:1}}, {counter:{name:"计数点",short:"标记",value:2}}]});
const before=structuredClone(defender);
assert.deepEqual(targetMarks(defender).map(x=>x[0]),["盾 2","闪 1","无敌","迟缓 ×2","标记 3"]);
assert.deepEqual(defender,before);
assert.equal(state.selectedActionCode,"protect");
assert.equal(state.stagedPayload.chainTarget.target_unit_id,enemy.id);
""")

    def test_target_selection_and_friendly_fire(self):
        self.run_js("""
action.preview = {requires_target:true, target_unit_ids:[defender.id], cells:[defender.position]};
assert(!ready());
state.stagedPayload = {chainTarget:{...enemy.position,target_unit_id:enemy.id}};
assert(!ready());
state.stagedPayload = {chainTarget:{...defender.position,target_unit_id:defender.id}};
assert(ready());
action.preview = {requires_target:true, cells:[{x:0,y:1}]};
assert(!ready());
state.stagedPayload = {chainTarget:{x:0,y:1}};
assert(ready());
action.preview = {requires_target:true, selection:{mode:"multi_unit", min_targets:1, max_targets:1},
  target_unit_ids:[defender.id]};
state.stagedPayload = {targetUnitIds:[]};
assert(!ready());
state.stagedPayload = {targetUnitIds:[defender.id]};
assert(ready());
const splash = {secondary_target_unit_ids:[enemy.id,ally.id,defender.id,"unseen"]};
assert.deepEqual(friendlyFire({code:"counter",preview:splash},defender),[ally]);
assert.deepEqual(friendlyFire({code:"light_wall",preview:splash},defender),[]);
""")

    def test_evasion_and_pierce_warnings_are_specific_to_the_selected_cells_and_targets(self):
        self.run_js("""
const {responseWarning,evasionHint} = await import("./static/tactical/chain-response.js");
const preview = {resets_attack:true, cells:[{x:0,y:0},{x:1,y:0}], outside_cells:[{x:0,y:0}]};
assert.match(responseWarning({code:"evasion",preview}),/普攻次数重置/);
assert.match(evasionHint(preview, {x:0,y:0}),/脱离.*重置/);
assert.match(evasionHint(preview, {x:1,y:0}),/仍在原攻击范围/);
assert.match(evasionHint({...preview,outside_cells:[]}),/无法脱离/);
assert.doesNotMatch(evasionHint({}, {x:1,y:0}),/脱离/);
const wall = {code:"light_wall",preview:{target_unit_ids:["a","b","c"], shield_break:{
  a:{pierce:"full",power:6,defense:3,damage:1}, b:{pierce:"half",power:4,defense:4,damage:.5}}}};
assert.match(responseWarning(wall),/2 名目标.*破盾/);
assert.match(responseWarning(wall,["a"]),/贯穿.*攻 6 对守 3.*基础伤害 1/);
assert.match(responseWarning(wall,["b"]),/半破魔.*基础伤害 0.5/);
assert.equal(responseWarning(wall,["c"]),"");
""")

    def test_response_forecast_follows_each_visible_pick_and_quotes_total_cost(self):
        self.run_js("""
const {responseHint,responseWarning} = await import("./static/tactical/chain-response.js");
const {responseTargets} = await import("./static/tactical/chain-targets.js");
Object.assign(action, {action_code:"light_wall", action_name:"光墙", preview:{
  target_unit_ids:[defender.id, ally.id], requires_target:true,
  selection:{mode:"multi_unit", min_targets:1, max_targets:2}, shield_break:{
    defender:{pierce:"full",power:6,defense:2,damage:1}
  }
}});
Object.assign(ally, {mana:3, skills:[{code:"light_wall",name:"光墙",
  mana_cost_per_target:1,temporary_shield_gain:1}]});
state.selectedActionCode = "light_wall";
const chosen = selectedAction();
assert.match(responseHint(chosen, false), /拖选.*2 名/);
state.stagedPayload = {targetUnitIds:[ally.id]};
assert.match(responseHint(chosen,true), /魔 3 → 2.*临时盾/);
assert.doesNotMatch(responseHint(chosen,true), /破盾/);
state.stagedPayload.targetUnitIds.push(defender.id);
const staged = structuredClone(state.stagedPayload);
assert.match(responseHint(chosen,true), /已选 2 名.*魔 3 → 1.*1 名有破盾风险.*基础伤害 1/);
const picked = responseTargets(chosen, ally, [defender.id,ally.id,enemy.id,"hidden"]);
assert.equal(picked.size,2);
assert.equal(picked.get(ally.id).label,"临盾 +1");
assert.equal(picked.get(defender.id).risk,true);
assert.match(picked.get(defender.id).detail,/基础伤害 1/);
assert.equal(responseTargets(chosen,enemy,[ally.id]).size,0);
assert.deepEqual(state.stagedPayload, staged);
chosen.preview.shield_break.ally = {pierce:"full",power:6,defense:3,damage:1};
assert.doesNotMatch(responseWarning(chosen), /1–1/);
ally.is_clone=true;
assert.match(responseTargets(chosen,ally,[ally.id]).get(ally.id).detail,/分身/);
""")

    def test_shield_pick_uses_the_current_window_and_only_one_safe_self(self):
        self.run_js("""
const {shieldChoice,shieldSelfPick} = await import("./static/tactical/chain-targets.js");
const {responseHint} = await import("./static/tactical/chain-response.js");
Object.assign(action, {action_code:"light_wall", action_name:"光墙", preview:{
  target_unit_ids:[ally.id], requires_target:true, selection:{mode:"multi_unit",min_targets:1,max_targets:1}
}});
Object.assign(ally,{mana:3,skills:[{code:"light_wall",name:"光墙",
  mana_cost_per_target:1,temporary_shield_gain:1}]});
state.selectedActionCode = "light_wall";
const choose = () => shieldSelfPick(selectedAction(),ally,chain);
queued.action_type = "attack";
assert.equal(choose(),"");
queued.target_unit_ids = [ally.id];
assert.equal(choose(),ally.id);
assert.match(shieldChoice(selectedAction(),ally).label,/只护自己/);
state.room.tutorial={lesson_id:"first_duel"};
assert.equal(choose(),"");
delete state.room.tutorial;
assert(!ready());  // drawing or inspecting a card never stages or submits anything
state.stagedPayload = {targetUnitIds:[choose()]};
assert(ready());
assert.match(responseHint(selectedAction(),true),/已选自己.*3 → 2.*临时盾/);
action.preview.target_unit_ids=[defender.id];
assert.equal(choose(),"");
assert(!ready());
assert.match(responseHint(selectedAction(),false),/目标已变化/);
assert.match(shieldChoice(selectedAction(),ally).label,/保护队友.*defender/);
action.preview.target_unit_ids=[ally.id,defender.id];
assert.equal(choose(),"");
assert.match(shieldChoice(selectedAction(),ally).label,/可保护 2 人.*最多选 1 人/);
action.preview.target_unit_ids=[ally.id];
ally.is_clone=true;
assert.equal(choose(),"");
ally.is_clone=false;
action.preview.shield_break={[ally.id]:{pierce:"full",power:5,defense:3,damage:1}};
assert.equal(choose(),"");
delete action.preview.shield_break;
queued.action_type="skill";
assert.equal(choose(),"");
""")

    def test_rider_covers_mount_and_skill_warning_never_fabricates_damage(self):
        self.run_js("""
const {shieldChoice,shieldTraitNote,responseTargets} = await import("./static/tactical/chain-targets.js");
const {responseHint,responseWarning} = await import("./static/tactical/chain-response.js");
Object.assign(ally,{mounted_on_unit_id:defender.id, mana:2, skills:[
  {code:"protection",name:"保护",shield_gain:2,mana_cost:1}
]});
action.action_code = state.selectedActionCode = "protection";
action.preview.target_unit_ids=[defender.id];
const chosen=selectedAction();
assert.match(shieldChoice(chosen,ally).label,/保护坐骑.*defender/);
assert.match(shieldChoice(chosen,ally).effect,/由坐骑.*2 层护盾/);
assert.match(responseHint(chosen,true),/坐骑.*defender.*魔 2 → 1.*护盾/);
queued.action_type="skill";
enemy.traits=[{name:"所有伤害破魔",description:"技能伤害破一层盾。"}];
assert.match(shieldTraitNote(queued),/发起方特性1.*破一层盾/);
assert(!shieldTraitNote(queued).includes("所有伤害破魔"));
assert.equal(shieldTraitNote({...queued,actor_id:"hidden"}),"");
assert.equal(responseWarning(chosen),"");
chosen.preview.shield_break={[defender.id]:{pierce:"full"}};
assert.match(responseWarning(chosen),/破魔.*可能/);
assert.match(responseHint(chosen,true),/坐骑.*破盾风险/);
assert.doesNotMatch(responseHint(chosen,true),/预计基础伤害|undefined|NaN/);
assert.equal(responseTargets(chosen,ally,[defender.id]).get(defender.id).detail,"破盾风险");
""")

    def test_wait_for_the_current_seat_without_announcing_another_reaction(self):
        self.run_js("""
const {responseWait} = await import("./static/tactical/chain-response.js");
const pending = {actor_is_ai:true,actor_id:ally.id,action_type:"chain_skip"};
assert.equal(responseWait({name:"听风"},pending,defender.id),"等待 听风 响应");
assert.equal(responseWait({name:"听风",ai_takeover:true},null,ally.id),"AI 正在响应");
assert.equal(responseWait({ai_takeover:true},pending,ally.id),"AI 将跳过响应");
pending.action_type="chain_react";
assert.equal(responseWait({is_ai:true},pending,ally.id),"AI 已选响应");
""")

    def test_preview_reverses_without_mutation_and_playback_follows_events(self):
        self.run_js("""
chain.chosen_reactions.push({actor_id:ally.id, display_name:"光墙"});
const before = structuredClone(chain);
assert.deepEqual(expectedOrder(chain, "保护").map(x => x.name), ["保护","光墙","盾击","普攻"]);
assert.deepEqual(chain,before);
const wall = {action_type:"reaction_skill"}, shield = {action_type:"reaction_action"};
const attack = {action_type:"attack"}, move = {action_type:"move"};
const groups = resolutionGroups([wall, {action_type:"defense"}, shield, attack, move]);
assert.deepEqual(groups.get(attack), [wall,shield,attack]);
assert.equal(groups.get(wall), groups.get(attack));
assert(!groups.has(move));
assert.deepEqual(resolutionGroups([wall]).get(wall), [wall]);
assert.equal(resolutionGroups([attack,move]).size,0);
""")
