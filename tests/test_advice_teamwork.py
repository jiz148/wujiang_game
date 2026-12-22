"""Exercise the browser's pure teamwork selector with actual player snapshots."""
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
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class TeamworkAdviceTests(unittest.TestCase):
    def check(self, actor_code, ally_code, script, *, ally_xy=(4, 2)):
        battle = Battle(width=10, height=10)
        actor = create_hero(actor_code, 1)
        ally = create_hero(ally_code, 1)
        enemy = create_hero("ellie", 2)
        for unit, xy in ((actor, (2, 2)), (ally, ally_xy), (enemy, (6, 2))):
            battle.add_unit(unit, Position(*xy))
        battle.configure_turn_order([u.unit_id for u in (actor, enemy, ally)], starting_index=0)
        battle.start_battle()
        if ally_code == "excel_r045":
            ally.current_hp = 0.75
            ally.mana_points = 2
        state = battle_state_for_viewer(battle, 1)
        state["test_ids"] = [actor.unit_id, ally.unit_id, enemy.unit_id]
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { teamworkAdvice } from './static/tactical/advice/teamwork.js';
const battle = JSON.parse(readFileSync(0, 'utf8'));
const [actor, ally, enemy] = battle.test_ids.map(id => battle.units.find(u => u.id === id));
const actions = battle.active_units.find(entry => entry.unit_id === actor.id).actions;
const action = code => actions.actions.find(a => a.code === code);
const hint = (subject = ally) => {
  const before = JSON.stringify(battle);
  const result = teamworkAdvice(actor, subject, battle, actions);
  assert.equal(JSON.stringify(battle), before);
  return result;
};
assert.equal(hint(enemy), null);
assert.deepEqual(hint(actor), hint());
""" + script],
            cwd=ROOT, input=json.dumps(state, ensure_ascii=False), text=True,
            encoding="utf-8", capture_output=True, timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_light_wall_reserves_mana_but_is_not_an_active_cast(self):
        self.check("excel_r188", "ellie", """
const wall = action('light_wall');
// Isolate the caster's passive. Ellie can now offer her own magic wall.
ally.skills = ally.skills.filter(s => s.code !== 'magic_wall');
assert.equal(wall.available, false);
assert.equal(hint().tone, 'support');
assert.match(hint().text, /艾莉.*光墙.*1魔/);
assert.deepEqual(hint().cells, ally.occupied_cells);
actor.mana = 0.5;
assert.equal(hint(), null);
actor.mana = 1;
assert.ok(hint());
actor.cannot_use_skills = true;
assert.equal(hint(), null);
actor.cannot_use_skills = false;
wall.preview.selection.max_targets = 0;
assert.equal(hint(), null);
wall.preview.selection.max_targets = 1;
wall.preview.target_unit_ids = [actor.id];
assert.equal(hint(), null);
""")

    def test_ally_wall_only_marks_available_aligned_landings(self):
        self.check("ellie", "excel_r188", """
const move = action('move');
assert.equal(hint().tone, 'move');
assert.match(hint().text, /洁拉.*光墙/);
for (const p of hint().cells) {
  assert.ok(move.preview.cells.some(q => p.x === q.x && p.y === q.y));
  const x = Math.abs(p.x - ally.position.x), y = Math.abs(p.y - ally.position.y);
  assert.ok(Math.max(x, y) <= 3 && (!x || !y || x === y));
  assert.ok(x || y);
}
move.available = false;
assert.equal(hint(), null);
ally.occupied_cells.push({x:5, y:2});
ally.mana = 1;
assert.deepEqual(hint().cells, ally.occupied_cells);
assert.match(hint().text, /洁拉.*1魔/);
ally.mana = 0;
assert.equal(hint(), null);
ally.mana = 1;
ally.stats.attack_range = 2;
assert.equal(hint(), null);
""", ally_xy=(5, 3))

    def test_light_wall_points_at_the_mount_and_requires_its_preview_id(self):
        self.check("excel_r188", "dragon_rider", """
const mount = battle.units.find(u => u.id === ally.mounted_on_unit_id);
assert.ok(mount);
assert.equal(hint().tone, 'support');
assert.deepEqual(hint().cells, mount.occupied_cells);
assert.ok(hint().text.includes(mount.name));
action('light_wall').preview.target_unit_ids = [ally.id];
assert.equal(hint(), null);
""")

    def test_wall_reposition_reserves_the_cost_of_blind_movement(self):
        self.check("excel_r188", "ellie", """
actor.statuses.push({name:'致盲'});
ally.skills = ally.skills.filter(s => s.code !== 'magic_wall');
actor.mana = 1;
assert.equal(hint(), null);
actor.mana = 2;
assert.equal(hint().tone, 'move');
assert.ok(hint().cells.every(p => Math.max(Math.abs(p.x - 2), Math.abs(p.y - 2)) === 1));
action('move').preview.selection.step_costs = {};
assert.equal(hint(), null);
""", ally_xy=(5, 3))

    def test_flying_shot_needs_a_legal_enemy_across_the_shield(self):
        self.check("excel_r388", "excel_r387", """
assert.equal(hint().tone, 'attack');
assert.match(hint().text, /盾虫.*艾莉.*加1/);
assert.deepEqual(hint().cells, [3, 4, 5, 6].map(x => ({x, y:2})));
action('wing_gust').available = false;
const shot = action('attack');
actions.attacks_left = 0;
assert.equal(hint(), null);
actions.attacks_left = 1;
enemy.statuses.push({name:'隐身'});
assert.equal(hint(), null);
enemy.stealth_revealed = true;
assert.equal(hint().tone, 'attack');
actor.performed_active_skill = true;
assert.equal(hint(), null);
actor.performed_active_skill = false;
shot.available = false;
assert.equal(hint(), null);
shot.available = true;
shot.preview.target_unit_ids = [ally.id];
assert.equal(hint(), null);
shot.preview.target_unit_ids = [enemy.id];
ally.occupied_cells = [{x:4,y:3}];
assert.equal(hint(), null);
ally.occupied_cells.push({x:4,y:2});
assert.equal(hint().tone, 'attack');
enemy.occupied_cells.push({x:3,y:2});
assert.equal(hint(), null);
enemy.occupied_cells.pop();
actor.traits = [];
assert.equal(hint(), null);
""")

    def test_gust_is_conditional_on_actual_movement(self):
        self.check("excel_r387", "excel_r388", """
assert.match(hint().text, /振翅起风.*炮虫.*各加1/);
assert.deepEqual(hint().cells, ally.occupied_cells);
ally.cannot_move = true;
assert.equal(hint(), null);
ally.cannot_move = false;
action('wing_gust').preview.target_unit_ids = [];
assert.equal(hint(), null);
""")

    def test_dragon_counts_only_present_allied_mages(self):
        self.check("dragon_rider", "chanter", """
const extra = {...ally, id:'extra', owner_seat_id:7, position:{x:4,y:5}, occupied_cells:[{x:4,y:5}]};
battle.units.push(extra);
for (const [id, patch] of Object.entries({clone:{is_clone:true}, summon:{is_summon:true},
    dead:{alive:false}, gone:{banished:true}, hidden:{position:null}, rival:{player_id:2}})) {
  const unit = {...ally, id, ...patch};
  battle.units.push(unit);
  assert.equal(hint(unit), null);
}
assert.match(hint().text, /2名法师.*回1魔.*回满/);
assert.deepEqual(hint().cells, [...ally.occupied_cells, ...extra.occupied_cells]);
ally.role = '贤者';
ally.skills = [];
assert.equal(hint(), null);
assert.match(hint(actor).text, /1名法师/);
""")

    def test_rock_healing_needs_actual_health_gap_points_and_action(self):
        self.check("bard", "excel_r045", """
assert.equal(hint().tone, 'danger');
assert.match(hint().text, /2魔力点.*回血.*1点.*巨大化/);
for (const patch of [{cannot_heal:true}, {hp:ally.max_hp}, {mana_points:1}, {mana_points:3},
    {attribute:'暗'}, {race:'恶魔'}, {race:'灵体'}, {is_clone:true}, {traits:[]}]) {
  const old = {...ally};
  Object.assign(ally, patch);
  assert.doesNotMatch(hint()?.text ?? '', /回血会扣|巨大化/);
  Object.assign(ally, old);
}
action('heal').available = false;
assert.doesNotMatch(hint()?.text ?? '', /回血会扣|巨大化/);
action('heal').available = true;
action('heal').preview.target_unit_ids = [actor.id];
assert.doesNotMatch(hint()?.text ?? '', /回血会扣|巨大化/);
""")
