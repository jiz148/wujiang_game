import shutil
import subprocess
import unittest
from pathlib import Path


class BattleForecastTests(unittest.TestCase):
    def run_js(self, script):
        if not shutil.which("node"):
            self.skipTest("requires Node.js")
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=Path(__file__).resolve().parents[1],
            timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_attack_target_summary_keeps_current_values_and_public_counters(self):
        self.run_js("""
import assert from 'node:assert/strict';
import {attackTargetSummary} from './static/tactical/attack-preview.js';
const room = {seats:[{player_id:2,name:'错位'}, {player_id:4,name:'青松'}]};
const target = {
  player_id:2, owner_seat_id:4, mana:0.5, base_stats:{mana:5},
  stats:{attack:0,defense:4,speed:3,attack_range:2,max_mana:6},
  statuses:[{name:'不应使用旧字段'}],
  status_effects:[{name:'中毒',count:2},
    {counter:{name:'毒蛇计数',short:'毒蛇',value:2}},
    {counter:{name:'毒蛇计数',short:'毒蛇',value:1}}],
};
const summary = attackTargetSummary(target, room);
assert.equal(summary.owner, '蓝队 · 青松');
assert.deepEqual(summary.metrics, [['攻','0'],['守','4'],['速','3'],['范','2'],['魔','0.5/6']]);
assert.equal(summary.status, '中毒 ×2 · 毒蛇 3');
assert.equal(target.status_effects[1].counter.value, 2);
target.magic_immunity = true;
target.mana = 0;
target.unbounded_mana = true;
const next = attackTargetSummary(target, room);
assert.equal(next.status, '魔免 · 中毒 ×2 +1');
assert.deepEqual(next.metrics.at(-1), ['魔','0/∞']);
assert.equal(attackTargetSummary({statuses:['禁移']}, null).status, '禁移');
assert.equal(attackTargetSummary({}, null).metrics[0][1], '–');
""")

    def test_touch_preview_consumes_its_click_but_not_the_next_tap(self):
        self.run_js("""
import assert from 'node:assert/strict';
const events = {};
const world = {addEventListener(name, callback) { events[name] = callback; }};
globalThis.document = {...world, getElementById:()=>world, querySelector:()=>null};
globalThis.window = {addEventListener(){}};
const {state} = await import('./static/core/state.js');
const {bindAttackInspection} = await import('./static/tactical/attack-preview.js');
const actor = {id:'A',position:{x:0,y:0},player_id:1,statuses:[]};
const target = {id:'B',position:{x:1,y:0},player_id:2,statuses:[]};
state.room = {mode:'bp',viewer_player_id:1};
state.battle = {units:[actor,target],input_player:1};
state.screen = 'battle';
state.selectedUnitId = actor.id;
state.selectedActionCode = 'attack';
state.selectedActionSnapshot = {code:'attack',kind:'attack',
  preview:{cells:[target.position],target_unit_ids:[target.id],requires_target:true}};
let timer, prevented, stopped;
globalThis.setTimeout = fn => (timer=fn);
globalThis.clearTimeout = () => {timer=null;};
bindAttackInspection(()=>{});
const down = () => events.pointerdown({pointerType:'touch',isPrimary:true,clientX:0,clientY:0,
  target:{closest:()=>({dataset:{x:'1',y:'0',unitId:'B'}})}});
function release(blocked) {
  events.pointerup();
  prevented = stopped = false;
  events.click({detail:1,preventDefault(){prevented=true;},stopImmediatePropagation(){stopped=true;}});
  assert.equal(prevented, blocked);
  assert.equal(stopped, blocked);
}
down();
timer();
assert.equal(state.hoveredUnitId, 'B');
release(true);
down();
assert.equal(state.hoveredUnitId, '');
release(false);
assert.equal(timer,null);
down();
events.pointermove({clientX:24,clientY:0});
assert.equal(timer,null);
release(true);
down();
target.banished = true;
timer();
assert.equal(state.hoveredUnitId, '');
release(true);
""")

    def test_hover_and_click_resolve_the_same_square_and_rider(self):
        self.run_js("""
import assert from 'node:assert/strict';
import {state} from './static/core/state.js';
import {hoveredUnit} from './static/core/net.js';
import {attackTargetIdAtCell} from './static/tactical/room-api.js';
import {aimedAttackTarget, setBoardHover} from './static/tactical/attack-preview.js';
const square = y => ({x:1,y});
const actor = {id:'A',position:{x:0,y:0},player_id:1,statuses:[]};
const mount = {id:'M',position:square(0),occupied_cells:[square(0),square(1)],
  player_id:2,statuses:[],ridden_by_unit_id:'R'};
const rider = {id:'R',position:square(0),player_id:2,statuses:[],mounted_on_unit_id:'M'};
const attack = {code:'attack',kind:'attack',
  preview:{cells:[square(0)],target_unit_ids:['M','R'],requires_target:true}};
Object.assign(state,{room:{mode:'bp',viewer_player_id:1},screen:'battle',
  battle:{units:[actor,mount,rider],input_player:1},selectedUnitId:actor.id,
  selectedActionCode:'attack',selectedActionSnapshot:attack});
function check(y, unitId, expected) {
  setBoardHover({dataset:{x:'1',y:String(y),unitId}});
  assert.deepEqual(state.hoveredBoardCell,square(y));
  const shown = aimedAttackTarget(attack,hoveredUnit(),state.hoveredBoardCell);
  assert.equal(shown?.id || '',expected);
  assert.equal(attackTargetIdAtCell(attack,1,y,hoveredUnit()),expected);
}
check(0,undefined,'M');
check(1,undefined,''); // Same body, but outside the attack's legal cells.
check(0,'R','R');
attack.preview.target_unit_ids=['R'];
check(0,undefined,'R'); // Only the rider is legal on this shared cell.
rider.statuses=[{name:'隐身'}];
check(0,undefined,'');
setBoardHover(null);
assert.equal(state.hoveredBoardCell,null);
assert.equal(state.hoveredUnitId,'');
""")

    def test_bound_unit_never_replaces_its_host_in_the_cell(self):
        self.run_js("""
import assert from 'node:assert/strict';
import {state} from './static/core/state.js';
import {activeOccupantAt, attachmentHost, hoveredUnit, visibleUnitAt} from './static/core/net.js';
import {attackTargetIdAtCell} from './static/tactical/room-api.js';
import {setBoardHover} from './static/tactical/attack-preview.js';
const p = {x:4,y:4};
const host = {id:'host',name:'深渊',position:p,player_id:2,statuses:[{name:'剧毒计数点'}]};
const snake = {id:'snake',name:'毒蛇。双头蛇',position:p,player_id:1,
  statuses:[{name:'双头蛇捆绑',carrier_id:host.id}]};
const attack = {code:'attack',kind:'attack',preview:{cells:[p],target_unit_ids:[host.id],requires_target:true}};
Object.assign(state,{room:{mode:'bp',viewer_player_id:1},screen:'battle',selectedUnitId:snake.id,
  selectedActionCode:'attack',selectedActionSnapshot:attack});
for(const units of [[snake,host],[host,snake]]) {
  state.battle = {units,input_player:1};
  assert.equal(activeOccupantAt(4,4),host);
  assert.equal(visibleUnitAt(4,4),host);
  setBoardHover({dataset:{x:"4",y:"4"}});
  assert.equal(hoveredUnit(),host);
  assert.equal(attackTargetIdAtCell(attack,4,4,hoveredUnit()),host.id);
  setBoardHover({dataset:{x:"4",y:"4",unitId:snake.id}});
  assert.equal(hoveredUnit(),snake);
}
const dart = {...snake,id:'dart',statuses:[{name:'飞靶附身',carrier_id:host.id}]};
state.battle.units = [dart,snake,host];
attack.preview.target_unit_ids = [host.id,dart.id];
assert.equal(attackTargetIdAtCell(attack,4,4,dart),dart.id);
assert.equal(activeOccupantAt(4,4),host);
assert.equal(attachmentHost(snake,[snake]),null);
assert.equal(attachmentHost(snake,[{...host,banished:true}]),null);
assert.equal(attachmentHost(snake,[{...host,statuses:[{name:'隐身'}]}]),null);
snake.position = {x:5,y:4};
assert.equal(attachmentHost(snake),null);
assert.equal(activeOccupantAt(5,4),snake);
""")

    def test_candidates_are_not_all_hit_and_cells_count_visible_bodies_once(self):
        self.run_js("""
import assert from 'node:assert/strict';
const panel = {};
globalThis.document = {querySelector:()=>null, addEventListener(){}, getElementById:()=>panel};
globalThis.window = {addEventListener(){}};
const {state} = await import('./static/core/state.js');
const {renderActionForecast} = await import('./static/tactical/battle-ui.js');
const cell = x => ({x,y:0});
const unit = (id,x) => ({id,name:id,position:cell(x),player_id:2,statuses:[],stats:{attack:4,defense:3}});
const actor = {...unit('主将',0),player_id:1};
state.room = {mode:'bp',viewer_player_id:1};
state.battle = {units:[actor,{...unit('甲',1),occupied_cells:[cell(1),cell(2)]},unit('乙',3),
  {...unit('隐者',4),statuses:[{name:'隐身'}]},{...unit('离场',5),banished:true}]};
state.selectedUnitId = actor.id;
const cells = [1,2,3,4,5].map(cell);
const target_unit_ids = ['甲','乙','隐者','离场','缺席'];
function forecast(kind, preview, staged=null) {
  state.selectedActionCode = kind;
  state.selectedActionSnapshot = {kind,code:kind,name:kind,preview};
  state.stagedPayload = staged;
  renderActionForecast();
  assert.doesNotMatch(panel.innerHTML, /隐者|离场|缺席/);
  return panel.innerHTML;
}
const attack = {cells,target_unit_ids,requires_target:true};
const pending = forecast('attack',attack);
assert.match(pending, /选一 · 甲、乙/);
assert.match(pending, /尚未选定/);
assert.doesNotMatch(pending, /约 |2 个/);
assert.match(pending, /保持在 [(]1, 1[)]/);
state.hoveredUnitId = '乙';
assert.match(forecast('attack',attack), /乙 约 1 血/);
assert.doesNotMatch(forecast('attack',attack,{targetUnitId:'甲'}), /乙 约/);
assert.match(forecast('skill',{...attack,selection:{mode:'multi_unit'}},{targetUnitIds:['甲']}), /已选 1 个 · 甲/);
const area = {...attack,selection:{mode:'pattern_cells',patterns:[cells]}};
assert.match(forecast('skill',area), /选定范围后显示/);
assert.match(forecast('skill',area,{cells}), /范围内可见 2 个 · 甲、乙/);
assert.match(forecast('skill',{cells,requires_target:false}), /范围内可见 2 个 · 甲、乙/);
assert.match(forecast('skill',{requires_target:false}), /无需选择/);
assert.match(forecast('attack',{...attack,target_unit_ids:['隐者']}), /暂无可见目标/);

const {attackCostText,describeAttack} = await import('./static/tactical/attack-preview.js');
const hit = {code:'attack',kind:'attack',preview:attack,attack_use_cost:1};
const victim = state.battle.units[2];
const detail = (props={}, rule='summary')=>describeAttack(hit,actor,{...victim,...props},rule);
assert.equal(detail().amount, '1');
const conditional = detail({hp:1, traits:[{variable_damage:true}]});
assert.equal(conditional.hp, '血 1');
assert.equal(conditional.conditional, true);
assert.equal(detail({hp:1, traits:[{name:'赌徒不失血'}]}).result, '受伤不扣血');
const odds = describeAttack(hit, {...actor,traits:[{name:'赌徒普攻'}]}, {...victim,hp:1});
assert.equal(odds.hp, '血 1');
assert.equal(odds.amount, '');
assert.match(odds.result, /概率/);
assert.equal(detail({hp:1, stats:{defense:4}}).hp, '血 1 → 0.5');
assert.equal(detail({stats:{defense:4}}).amount, '0.5');
assert.equal(detail({stats:{defense:4}}, 'spreadsheet').amount, '1');
assert.equal(detail({stats:{defense:17}}).amount, '<0.01');
assert.equal(detail({stats:{} }).amount, '');
assert.equal(detail({}, 'unknown').amount,'');
assert.equal(describeAttack(hit,{...actor,stats:{attack:0}},victim).amount, '0');
assert.equal(detail({banished:true}), null);
assert.equal(detail({cannot_be_targeted:true}), null);
assert.equal(detail({statuses:[{name:'隐身'}]}), null);
for (const change of [{physical_immunity:true},{dodge_charges:1},{total_shields:2},
                      {mounted_on_unit_id:'mount'},{occupied_cells:[cell(3),cell(4)]}]) {
  assert.equal(detail(change).amount, '');
}
assert.match(detail({total_shields:2}).note,/护盾 ×2/);
assert.equal(describeAttack({...hit,preview:{allied_heal_target_ids:[victim.id]}},actor,victim).healing, true);
assert.equal(attackCostText({...hit,attack_use_cost:0},actor),'不占攻击次数');
assert.equal(attackCostText({...hit,attack_use_cost:3},actor),'3 次普攻');
assert.equal(attackCostText(hit,{...actor,statuses:[{name:'致盲'}]}),'1 次普攻 + 1 魔');
""")
