"""Exercise interactions between teammate suggestions, using the viewer's real previews."""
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


def view(*codes, positions=None, decline=False):
    game = Battle(width=10, height=10)
    codes = [*codes, "ellie"]
    heroes = [create_hero(code, 2 if index == len(codes) - 1 else 1) for index, code in enumerate(codes)]
    for index, hero in enumerate(heroes):
        point = positions[index] if positions else (3 + index, 3)
        game.add_unit(hero, Position(*point))
    game.configure_turn_order([h.unit_id for h in heroes])
    game.start_battle()
    if decline:
        game.perform_action({"type": "damage_choice", "unit_id": game.pending_damage_choice["unit_id"],
                             "target_unit_id": "decline"})
    data = battle_state_for_viewer(game, 1)
    data["ids"] = [h.unit_id for h in heroes]
    return data


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class AdvicePairTests(unittest.TestCase):
    def check(self, states, script):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { teamworkAdvice } from './static/tactical/advice/teamwork.js';
import { currentReading } from './static/tactical/hero-advice.js';
const cases = JSON.parse(readFileSync(0, 'utf8'));
for (const [index, battle] of cases.entries()) {
  const units = battle.ids.map(id => battle.units.find(u => u.id === id));
  const [actor, ally] = units;
  const foe = units.at(-1);
  const actions = battle.active_units.find(b => b.unit_id === actor.id)?.actions ?? battle.active_units[0].actions;
  const action = code => actions.actions.find(a => a.code === code);
  const hint = (subject = ally) => {
    const before = JSON.stringify(battle);
    const result = teamworkAdvice(actor, subject, battle, actions);
    assert.equal(JSON.stringify(battle), before);
    if (result) {
      assert.ok(Number.isFinite(result.priority) && result.cells.length);
      assert.doesNotMatch(result.text, /undefined|NaN|\[object Object\]/);
      for (const p of result.cells) assert.ok(Number.isFinite(p.x) && Number.isFinite(p.y));
    }
    return result;
  };
  assert.equal(hint(foe), null);
""" + script + "\n}"],
            cwd=ROOT, input=json.dumps(states, ensure_ascii=False), text=True,
            encoding="utf-8", capture_output=True, timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_optional_sacrifice_takes_precedence_over_team_advice(self):
        points = [(3, 3), (4, 3), (5, 3), (8, 3)]
        self.check([view("excel_r255", "excel_r254", "excel_r274", positions=points, decline=skip)
                    for skip in (False, True)], """
if (!index) {
  assert.match(battle.pending_damage_choice.action_name, /胡帕轮初献祭/);
  assert.equal(hint(actor), null);
  assert.equal(hint(), null);
} else {
  assert.ok(!battle.pending_damage_choice);
  assert.match(hint().text, /盾墙/);
}
""")

    def test_one_urgent_tip_and_explicit_focus_across_seats(self):
        self.check([view("excel_r255", "excel_r254", "excel_r287",
                         positions=[(3, 3), (4, 3), (3, 2), (7, 3)])], """
ally.owner_seat_id = 7;
assert.match(hint(actor).text, /攻4.*相邻友军/);
assert.match(hint().text, /盾墙.*守4/);
const reading = currentReading(actor, ally, battle, actions);
assert.equal(reading.entries.filter(t => t.teamwork).length, 1);
assert.equal(reading.entries[0].speaker, actor);
assert.equal(reading.entries[1].speaker, ally);
assert.equal(currentReading(actor, foe, battle, actions).entries[0].speaker, actor);
battle.units.reverse();
assert.match(hint(actor).text, /相邻友军/);
assert.match(hint().text, /盾墙/);
battle.pending_chain = {};
assert.equal(hint(actor), null);
""")

    def test_giant_shield_previews_and_stacking(self):
        self.check([view("excel_r256", "excel_r254"), view("excel_r255", "excel_r254")], """
assert.match(hint().text, index ? /盾墙.*守4.*分开/ : /盾墙.*守5.*分开/);
action('shield_wall').preview.target_unit_ids = [];
if (index) {
  assert.match(hint().text, /举盾/);
  ally.statuses.push({name:'举盾'});
}
assert.match(hint().text, /已有.*减伤/);
""")

    def test_movement_help_distinguishes_each_trait(self):
        codes = [191, 192, 193, 195, 196, 387, 388, 217]
        self.check([view("excel_r079", f"excel_r{k}") for k in codes], """
const expected = [/攻和魔能力值/, /守和魔能力值/, /重置剑斗之魂/, /移动两次/, /重置大招/,
                  /攻守各加2/, /攻守速各加1/, /暂存/];
assert.match(hint().text, expected[index]);
assert.deepEqual(hint().cells, ally.occupied_cells);
ally.statuses.push({name:'八龙封印'});
assert.doesNotMatch(hint()?.text ?? '', /心眼·移位/);
ally.statuses.pop();
action('shiki_heart_eye_move').available = false;
assert.doesNotMatch(hint()?.text ?? '', /心眼·移位/);
""")

    def test_alexander_does_not_gain_cooperation_from_skills(self):
        self.check([view("excel_r079", "excel_r194", positions=[(3, 3), (4, 3), (7, 3)])], """
assert.match(hint().text, /非技能效果位移/);
action('shiki_heart_eye_move').available = false;
battle.next_turn_unit_id = foe.id;
assert.match(hint().text, /魔免光环/);
""")

    def test_shield_resources_and_bp_restrictions(self):
        self.check([view("jade", "fire_funeral"), view("ellie", "fire_funeral")], """
const shield = action(index ? 'magic_wall' : 'ion_shield');
actions.actions = [shield];
assert.equal(shield.available, false);
assert.match(hint().text, index ? /魔墙.*留1魔/ : /离子盾.*无需留魔/);
if (index) actor.mana = 0;
else shield.uses_this_turn = shield.max_uses_per_turn;
assert.equal(hint(), null);
actor.mana = 2;
shield.uses_this_turn = 0;
battle.field_effects = [{name:'BP特殊模式：真男人模式'}];
assert.equal(hint(), null);
""")

    def test_next_hero_focus_and_visible_targets(self):
        self.check([view("excel_r254", "excel_r104")], """
assert.match(hint().text, /前锋侠.*平射.*降守1/);
assert.deepEqual(hint().cells, foe.occupied_cells);
action('shield_flat_shot').available = false;
action('shield_raise').available = false;
foe.total_shields = 1;
assert.match(hint().text, /耗盾/);
battle.next_turn_unit_id = foe.id;
assert.doesNotMatch(hint()?.text ?? '', /耗盾/);
battle.next_turn_unit_id = ally.id;
foe.statuses.push({name:'隐身'});
assert.doesNotMatch(hint()?.text ?? '', /艾莉|耗盾/);
foe.stealth_revealed = true;
assert.match(hint().text, /耗盾/);
""")

    def test_fixed_sweeps_only_warn_when_allies_really_included(self):
        self.check([view("excel_r210", "fire_funeral"),
                    view("excel_r351", "fire_funeral", positions=[(2, 3), (4, 3), (4, 4)]),
                    view("excel_r120", "fire_funeral")], """
if (index !== 2) {
  assert.equal(hint().tone, 'danger');
  assert.match(hint().text, /普攻也会打到/);
  actions.attacks_left = 0;
}
assert.doesNotMatch(hint()?.text ?? '', /普攻也会打到/);
""")

    def test_safe_pattern_avoids_all_allied_footprints(self):
        self.check([view("fire_funeral", "excel_r104")], """
const result = hint();
assert.match(result.text, /穿刺.*避开/);
assert.ok(action('pierce').preview.selection.patterns.includes(result.cells));
assert.ok(result.cells.some(p => p.x === foe.position.x && p.y === foe.position.y));
const extras = result.cells.filter(p => p.x !== foe.position.x || p.y !== foe.position.y);
assert.equal(extras.length, 1);
battle.units.push({...ally, id:'summon', is_summon:true, position:extras[0], occupied_cells:extras});
const alt = hint();
if (alt?.caption === '避开友军') assert.ok(alt.cells.every(p => p.x !== extras[0].x || p.y !== extras[0].y));
action('pierce').preview.selection.patterns = [result.cells];
assert.notEqual(hint()?.caption, '避开友军');
""")

    def test_passive_support_and_point_ownership(self):
        self.check([view("excel_r175", "fire_funeral"), view("excel_r192", "fire_funeral"),
                    view("excel_r281", "fire_funeral"), view("excel_r353", "fire_funeral")], """
const skill = action(['hope_strange_shield','gladiator_roar','mercury_defense','haunting'][index]);
actions.actions = [skill];
actor.mana_points = 1;
assert.ok(hint().text.includes(skill.name));
if (!index) actor.mana_points = 0;
else actor.cannot_use_skills = true;
assert.equal(hint(), null);
""")
