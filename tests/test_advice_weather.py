"""Public player snapshots for weather, area collisions and aura teamwork."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.mechanics.water_weather import WaterWeatherField
from wujiang.tactical.heroes.special_force_energy import add_energy
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class WeatherAdviceTests(unittest.TestCase):
    def check(self, actor_code, ally_code, script, *, xy=(6, 5), prepare=None):
        battle = Battle(width=12, height=12)
        actor, ally = (create_hero(code, 1) for code in (actor_code, ally_code))
        enemy = create_hero("dark_human", 2)
        for unit, pos in ((actor, (3, 5)), (ally, xy), (enemy, (10, 5))):
            battle.add_unit(unit, Position(*pos))
        battle.configure_turn_order([u.unit_id for u in (actor, enemy, ally)], starting_index=0)
        battle.start_battle()
        if prepare:
            prepare(battle, actor, ally)
        state = battle_state_for_viewer(battle, 1)
        state["pair"] = [actor.unit_id, ally.unit_id, enemy.unit_id]
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { weatherAdvice } from './static/tactical/advice/team-weather.js';
const battle = JSON.parse(readFileSync(0, 'utf8'));
const {units, field_effects:fields} = battle;
const [actor, ally, enemy] = battle.pair.map(id => units.find(u => u.id === id));
const actions = battle.active_units.find(u => u.unit_id === actor.id).actions;
const action = code => actions.actions.find(s => s.code === code);
const hint = (overrides = {}) => {
  const before = JSON.stringify(battle);
  const available = actions.actions.filter(a => a.available);
  const result = weatherAdvice({actor, ally, team:[actor, ally], units, battle, actions, available, ...overrides});
  assert.equal(JSON.stringify(battle), before);
  if (result) {
    assert.ok(result.cells.length > 0 && result.caption && Number.isInteger(result.priority));
    assert.ok(result.cells.every(p => Number.isInteger(p.x) && Number.isInteger(p.y)));
  }
  return result;
};
""" + script],
            cwd=ROOT, input=json.dumps(state, ensure_ascii=False), text=True,
            encoding="utf-8", capture_output=True, timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_water_home_is_one_real_pattern_and_checks_variable_cost(self):
        self.check("excel_r272", "excel_r230", """
const home = action('water_home');
action('azure_gem').available = false;
assert.equal(home.mana_cost, 0);
assert.match(hint().text, /家乡.*大海.*海马骑士.*复制/);
assert.equal(hint().cells.length, 25);
assert.ok(home.preview.selection.patterns.includes(hint().cells));
assert.ok(hint().cells.some(p => p.x === ally.position.x && p.y === ally.position.y));
actor.mana = 0;
assert.ok(hint());
home.mana_cost = 1;
assert.equal(hint(), null);
actor.mana = 1;
assert.match(hint().text, /1魔/);
home.preview.selection.patterns = [];
assert.equal(hint(), null);
""")

    def test_same_weather_checks_whole_body_and_rain_can_overlap_sea(self):
        def prepare(battle, actor, ally):
            edge = battle.unit_cells(ally)[-1]
            battle.add_field_effect(WaterWeatherField("大海", [edge], duration=3), source=actor)

        self.check("excel_r272", "excel_r185", """
assert.ok(ally.occupied_cells.length > 1);
assert.notDeepEqual(ally.position, fields[0].cells[0]);
assert.match(hint().text, /碧蓝宝石.*暴雨/);
assert.ok(action('azure_gem').preview.selection.patterns.includes(hint().cells));
action('azure_gem').available = false;
assert.equal(hint(), null);
fields[0].cells = [{x:0,y:0}];
assert.match(hint().text, /大海.*水炮鱼/);
""", prepare=prepare)

    def test_sea_emperor_loses_free_cast_when_second_weather_is_added(self):
        def prepare(battle, actor, ally):
            cast = ally.get_skill("atlantis")
            cast.spend_resources(battle, ally)
            cast.execute(battle, ally, {})

        self.check("excel_r272", "excel_r176", """
assert.equal(hint().tone, 'danger');
assert.match(hint().text, /暴雨.*海皇.*失去.*免费/);
fields.push({...fields[0], name:'暴雨', weather_name:'暴雨'});
assert.equal(hint().tone, 'support');
assert.doesNotMatch(hint().text, /免费/);
""", prepare=prepare)

    def test_sanctuary_two_names_angel_trait_and_inactive_aura(self):
        self.check("excel_r188", "excel_r360", """
assert.equal(ally.race, '鸟人');
assert.match(hint().text, /天空圣域.*阿加德.*魔上限/);
const field = {name:'天空圣域', weather_name:'天空圣域', cells:ally.occupied_cells};
fields.push(field);
assert.equal(hint(), null);
field.cells = [];
assert.ok(hint());
field.name = field.weather_name = '天空的圣域';
assert.equal(hint(), null);
fields.pop();
ally.traits = [];
assert.equal(hint(), null);
""")

    def test_new_weather_requires_actor_action_and_eligible_ally(self):
        for source, friend, code, words in [
            ("excel_r187", "fire_funeral", "pandemonium", "万魔殿.*火葬者.*一半"),
            ("excel_r337", "excel_r186", "wetland_grassland", "湿地草原.*普攻.*反击.*破魔"),
            ("excel_r071", "excel_r067", "big_avalanche", "石猴.*速加2"),
            ("excel_r071", "ellie", "big_avalanche", "艾莉.*不能移动"),
            ("excel_r216", "excel_r383", "frost_weather", "提玛.*一半"),
            ("excel_r383", "excel_r216", "small_frost", "青冰白玉龙.*三分之一"),
            ("excel_r384", "ellie", "small_frost", "艾莉.*多付1魔"),
            ("excel_r173", "excel_r230", "sky_fire", "烈日.*海马骑士.*减1"),
            ("excel_r211", "fire_funeral", "sun_wheel_summon", "日轮.*烈日.*加1"),
            ("excel_r305", "ellie", "electromagnetic_field", "电磁场.*付魔.*1/8"),
            ("excel_r028", "ellie", "kings_insight", "看破.*被动.*3/4"),
            ("excel_r263", "ellie", "floating_crane_city", "浮鹤城.*一半"),
            ("excel_r282", "excel_r283", "poison_marsh", "双头蛇.*剧毒计数点"),
        ]:
            with self.subTest(source=source, friend=friend):
                self.check(source, friend, f"""
assert.match(hint().text, new RegExp('{words}'));
action('{code}').available = false;
assert.doesNotMatch(hint()?.text || '', new RegExp('{words}'));
""")

    def test_marked_ally_and_weather_immunity_skip_mist_risk(self):
        self.check("excel_r027", "ellie", """
assert.match(hint().text, /无常之雾.*失败/);
for (const name of ['侯鸟标记','终结','代行契约附着']) {
  ally.statuses.push({name});
  assert.equal(hint(), null);
  ally.statuses.pop();
}
""")

    def test_local_marsh_needs_real_cell_and_distinct_counter(self):
        self.check("excel_r284", "ellie", """
assert.equal(hint(), null);
ally.statuses.push({name:'剧毒计数点'});
assert.equal(hint(), null);
ally.statuses.push({name:'毒蛇计数点'});
assert.match(hint().text, /毒蛇计数点.*减1速/);
action('python_poison_spread').preview.cells = [];
assert.equal(hint(), null);
""", xy=(5, 5))

    def test_castle_change_loss_requires_unique_coverage_and_knight(self):
        self.check("excel_r177", "excel_r179", """
assert.equal(hint().tone, 'danger');
assert.match(hint().text, /枪左.*速加1.*剑士/);
fields.push({...fields[0], source_unit_id:'another'});
assert.equal(hint().tone, 'support');
fields.pop();
action('red_lion_change').available = false;
assert.equal(hint().tone, 'support');
actor.role = '剑士';
assert.equal(hint(), null);
""")

    def test_shield_aura_uses_legal_cheapest_landing_and_avoids_silence(self):
        self.check("jade", "excel_r225", """
assert.match(hint().text, /立场/);
action('stance').available = false;
const area = fields[0].cells;
const steps = action('move').preview.cells.filter(p => area.some(q => p.x===q.x && p.y===q.y));
assert.ok(steps.length >= 2);
const [a,b] = steps;
const stops = () => [{anchor:a,cost:2},{anchor:b,cost:1}];
assert.equal(hint(), null);
assert.equal(hint({stops}).tone, 'move');
assert.match(hint({stops}).text, /屏障.*减2/);
assert.deepEqual(hint({stops}).cells, [b]);
fields.push({name:'刀锋无效化',cells:[b]});
assert.deepEqual(hint({stops}).cells, [a]);
actor.cannot_move = true;
assert.equal(hint({stops}), null);
""", xy=(5, 5))

    def test_blade_disables_adjacent_trait_in_either_direction(self):
        for pair in [("excel_r269", "jade"), ("jade", "excel_r269")]:
            self.check(*pair, """
assert.equal(hint().priority, 98);
assert.match(hint().text, /刀锋剑士也会压制/);
fields.length = 0;
assert.doesNotMatch(hint()?.text || '', /刀锋剑士也会压制/);
""", xy=(4, 5))

    def test_air_ring_needs_entire_body_in_one_choice(self):
        self.check("excel_r218", "excel_r036", """
const ring = action('air_ring').preview.selection;
const area = hint().cells;
assert.ok(ring.patterns.includes(area));
ally.occupied_cells.push({x:1,y:5});
assert.ok(ring.patterns.some(p => p.some(q => q.x===1 && q.y===5)));
assert.equal(hint(), null);
""")

    def test_energy_shield_checks_current_counter_and_preview_targets(self):
        self.check("excel_r315", "ellie", """
assert.match(hint().text, /新能源.*下个全局回合.*艾莉/);
const shield = action('zero_energy_shield');
shield.preview.target_unit_ids = [actor.id];
assert.equal(hint(), null);
shield.preview.target_unit_ids.push(ally.id);
actor.statuses.find(s => s.name==='新能源计数点').amount = 0;
assert.equal(hint(), null);
""", prepare=lambda _, actor, ally: add_energy(actor, 1))

    def test_passive_auras_require_current_eligibility(self):
        self.check("excel_r154", "excel_r071", """
assert.match(hint().text, /免费保护/);
assert.equal(hint({special:s => s==='真男人模式'}), null);
ally.skills.find(s => s.code==='protection').extra_turn_uses_available = false;
assert.equal(hint(), null);
""", xy=(5, 5))
        self.check("excel_r139", "ellie", r"""
assert.equal(hint(), null);
ally.hp = 0.5;
assert.match(hint().text, /索拉周围11×11.*1\/4血/);
assert.equal(hint({special:s => s==='老一套对我没用'}), null);
fields[0].cells.length = 0;
assert.equal(hint(), null);
""")
        self.check("excel_r271", "ellie", """
assert.match(hint().text, /指挥骑士周围5×5.*攻加1/);
actor.statuses.push({name:'绝对零度'});
assert.equal(hint(), null);
""", xy=(5, 5))

    def test_watanuki_warns_only_for_paid_direct_selection(self):
        def prepare(battle, actor, ally):
            heal = actor.get_skill("heal")
            payload = {"target_unit_id": ally.unit_id}
            self.assertEqual(heal.mana_cost_for_payload(battle, actor, payload), 2)

        self.check("bard", "excel_r039", """
for (const a of actions.actions) if (a.code !== 'heal') a.available = false;
assert.match(hint().text, /四月一日.*回血.*加倍/);
action('heal').mana_cost = 0;
assert.equal(hint(), null);
action('heal').mana_cost = 1;
action('heal').preview.target_unit_ids = [actor.id];
assert.equal(hint(), null);
action('heal').preview.target_unit_ids.push(ally.id);
fields[0].source_unit_id = enemy.id;
assert.equal(hint(), null);
""", xy=(5, 5), prepare=prepare)

    def test_sandstorm_affects_current_body_and_absorption_preview(self):
        self.check("ellie", "rock_god", """
assert.match(hint().text, /岩神.*沙尘伤害/);
fields[0].cells = [];
assert.equal(hint(), null);
""")
        self.check("rock_god", "ellie", """
assert.match(hint().text, /岩吸.*护盾/);
action('rock_absorb').preview.target_unit_ids = [];
assert.equal(hint(), null);
""")

    def test_electromagnetism_danger_requires_own_side_and_nonzero_cost(self):
        def prepare(battle, actor, ally):
            cast = ally.get_skill("electromagnetic_field")
            cast.spend_resources(battle, ally)
            cast.execute(battle, ally, {})
            actor.current_hp = actor.max_health / 8

        self.check("ellie", "excel_r305", """
assert.equal(hint().priority, 98);
assert.match(hint().text, /实付魔/);
assert.equal(hint({available:actions.actions.filter(a => a.available && a.mana_cost===0)}), null);
fields[0].weather_owner_player_id = enemy.player_id;
assert.equal(hint(), null);
""", prepare=prepare)

    def test_collateral_requires_real_enemy_and_no_clear_enemy_pattern(self):
        self.check("excel_r097", "ellie", """
const shape = action('hero_king_ea').preview.selection;
const includes = (p, u) => p.some(q => q.x === u.position.x && q.y === u.position.y);
const hit = shape.patterns.find(p => includes(p, ally) && includes(p, enemy));
const clear = shape.patterns.find(p => !includes(p, ally) && includes(p, enemy));
assert.ok(hit && clear);
shape.patterns = [hit];
assert.match(hint().text, /EA.*艾莉.*永久消失/);
assert.equal(hint({units:[actor,ally]}), null);
shape.patterns = [hit,clear];
assert.equal(hint(), null);
""", xy=(5, 5))
