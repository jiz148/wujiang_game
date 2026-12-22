import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle
from wujiang.tactical.heroes.asura import AsuraManaCoinTrait
from wujiang.tactical.heroes.golden_wheel_lucun import SkySacrificeWall
from wujiang.tactical.heroes.lone_traveler_watanuki import WatanukiDoubleManaField
from wujiang.tactical.heroes.registry import create_hero


class OutcomePreviewTests(unittest.TestCase):
    def run_js(self, script, **data):
        if not shutil.which("node"):
            self.skipTest("requires Node.js")
        source = """
import assert from 'node:assert/strict';
import {state} from './static/core/state.js';
import {selectionOutcome} from './static/tactical/outcome-preview.js';
import {describeAttack} from './static/tactical/attack-preview.js';
const actor = {id:'a', mana:4, mana_points:3, player_id:1, statuses:[], stats:{attack:4}};
state.selectedUnitId = actor.id;
state.battle = {units:[actor], active_units:[{unit_id:actor.id, actions:{attacks_left:2}}]};
const quote = action => selectionOutcome(action, actor);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", source + "const data = " + json.dumps(data) + ";\n" + script],
            cwd=Path(__file__).resolve().parents[1], timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_real_chain_skills_and_duplicate_or_stale_target_ids(self):
        battle = Battle(width=8, height=8)
        gina = create_hero("excel_r295", 1)
        skills = [s.to_public_dict(battle) for s in gina.skills if s.code in ("light_wall", "protection")]
        wall = SkySacrificeWall().to_public_dict(battle)
        self.assertNotIn("mana_cost_per_target", wall)
        self.assertNotIn("temporary_shield_gain", wall)
        self.run_js("""
actor.skills = data.skills;
const action = {kind:'skill', code:'light_wall', unit_id:'a', action_name:'光墙',
  preview:{selection:{mode:'multi_unit'}, target_unit_ids:['b','c']}};
state.selectedActionCode = action.code;
state.stagedPayload = {};
assert.equal(quote(action), null);
state.stagedPayload.targetUnitIds = ['b','b','c'];
const snapshot = JSON.stringify(state.battle);
assert.deepEqual(quote(action), {cost:'魔 4 → 2',effect:'2 人各 +1 临时盾'});
assert.equal(JSON.stringify(state.battle), snapshot);
assert.deepEqual(state.stagedPayload.targetUnitIds,['b','b','c']);
state.stagedPayload.targetUnitIds = ['b'];
assert.deepEqual(quote(action), {cost:'魔 4 → 3',effect:'+1 临时盾'});
state.battle.units.push({id:'b', is_clone:true});
assert.equal(quote(action).effect, '分身可能消散');
state.stagedPayload.targetUnitIds = ['stale'];
assert.equal(quote(action), null);
assert.equal(quote({...action, unit_id:'other'}), null);
assert.deepEqual(quote({kind:'skill', code:'protection', action_name:'保护'}), {cost:'魔 4 → 3',effect:'+2 护盾'});
assert.deepEqual(quote(data.wall), {cost:data.wall.mana_cost_text, effect:''});
""", skills=skills, wall=wall)

    def test_special_payments_never_display_an_unverified_balance(self):
        battle = Battle(width=8, height=8)
        self.run_js("""
const spell = {kind:'skill', code:'test', mana_cost:1.5};
state.selectedActionCode = spell.code;
state.stagedPayload = {};
assert.equal(quote({...spell, available:false}), null);
assert.equal(quote({...spell, _copyWrapperCode:'copy'}), null);
assert.equal(quote({...spell, mana_payer_unit_id:'hidden'}).cost, '费 1.5 魔');
state.battle.units.push({id:'payer',name:'友军',mana:3});
assert.equal(quote({...spell, mana_payer_unit_id:'payer'}).cost, '友军代付魔 3 → 1.5');
actor.traits = [data.coin];
assert.equal(quote(spell).cost, '基础费用 1.5 魔');
actor.traits = [];
state.battle.field_effects = [data.field];
assert.equal(quote(spell).cost, '场地可能影响魔费');
state.battle.field_effects = [];
assert.equal(quote({...spell, variable_mana_cost:true}).cost, '按选择计费');
const pay = {...spell, preview:{payment_options:[{code:'full',label:'全额'},{code:'less',label:'减攻费0.5魔'}]}};
assert.equal(quote(pay), null);
state.stagedPayload.paymentCode = 'less';
assert.equal(quote(pay).cost, '减攻费0.5魔');
assert.equal(quote({...spell, mana_cost:0, mana_point_cost:2}).cost, '魔力点 3 → 1');
assert.equal(quote({...spell, mana_cost:0, preview:{free_uses_remaining:2}}).cost, '免费次数 2 → 1');
assert.equal(quote({...spell, max_uses_per_battle:2, uses_this_battle:1}).effect, '本场 1 → 0 次');
""", coin=AsuraManaCoinTrait().to_public_dict(battle), field=WatanukiDoubleManaField("b").to_public_dict(battle))

    def test_basic_attack_and_variant_or_defense_fallback(self):
        self.run_js("""
const attack = {kind:'attack', code:'attack', attack_use_cost:1,
  attackVariants:[{code:'special', name:'特殊攻击', attack_use_cost:2}]};
const target = {id:'b', player_id:2, hp:1, stats:{defense:4}, statuses:[], position:{x:0,y:0}};
state.selectedActionCode = attack.code;
state.stagedPayload = {};
assert.equal(quote(attack).cost, '普攻 2 → 1');
assert.equal(describeAttack(attack,actor,target).hp, '血 1 → 0.5');
assert.equal(describeAttack(attack,actor,{...target,hp:0.502}).hp, '血 0.5 → <0.01');
assert.equal(describeAttack(attack,actor,{...target,total_shields:1}).hp, '血 1');
const immune = describeAttack(attack,actor,{...target,physical_immunity:true,magic_immunity:true});
assert.equal(immune.amount,'');
assert(immune.note.includes('无敌'));
assert.equal(describeAttack(attack,actor,{...target,mounted_on_unit_id:'c'}).amount, '');
state.stagedPayload.attackVariant = 'special';
assert.equal(quote(attack).cost, '普攻 2 → 0');
assert.equal(describeAttack(attack,actor,target).amount, '');
""")
