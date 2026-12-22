"""Snake advice must use the acting player's legal previews and distinct counters."""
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
from wujiang.tactical.heroes.snake_king import SnakeCounterStatus, VenomCounterStatus
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def scene(code="excel_r284", ally="excel_r283", foe="fire_funeral", *,
          ally_at=(3, 4), foe_at=(4, 3), venom=0, snakes=0, cast=None):
    game = Battle(width=10, height=10)
    units = [create_hero(code, 1), create_hero(ally, 1), create_hero(foe, 2)]
    for unit, point in zip(units, [(3, 3), ally_at, foe_at]):
        game.add_unit(unit, Position(*point))
    game.configure_turn_order([u.unit_id for u in units])
    game.start_battle()
    actor, _, target = units
    for counter, count in ((VenomCounterStatus, venom), (SnakeCounterStatus, snakes)):
        for _ in range(count):
            target.add_status(counter(), source=actor)
    if cast:
        payload = ({"target_unit_id": target.unit_id} if cast == "python_big_fang" else
                   {"cells": [{"x": x, "y": y} for x in (2, 3) for y in (2, 3)]})
        game.perform_action({"type": "skill", "unit_id": actor.unit_id, "skill_code": cast, **payload})
        while game.pending_chain:
            game.perform_action({"type": "chain_skip"})
    view = battle_state_for_viewer(game, 1)
    view["ids"] = [u.unit_id for u in units]
    return view


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class VenomAdviceTests(unittest.TestCase):
    def check(self, cases, assertions):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {venomAdvice} from './static/tactical/advice/venom.js';
import {currentReading} from './static/tactical/hero-advice.js';
import {adviceHighlight} from './static/tactical/advice/highlights.js';
import {state} from './static/core/state.js';
for (const [index, battle] of JSON.parse(readFileSync(0, 'utf8')).entries()) {
  const [actor, ally, foe] = battle.ids.map(id => battle.units.find(u => u.id === id));
  const actions = battle.active_units.find(a => a.unit_id === actor.id).actions;
  const action = code => actions.actions.find(a => a.code === code);
  function hint(subject = actor) {
    const before = JSON.stringify(battle);
    const entry = venomAdvice({actor, subject, battle, actions, enemy:subject.player_id !== actor.player_id});
    assert.equal(JSON.stringify(battle), before);
    if (entry) {
      assert.ok(entry.cells.length && Number.isFinite(entry.priority));
      assert.doesNotMatch(entry.text, /undefined|NaN/);
    }
    return entry;
  }
""" + assertions + "\n}"],
            cwd=ROOT, input=json.dumps(cases, ensure_ascii=False), text=True,
            encoding="utf-8", capture_output=True, timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_card_starts_on_relevant_page_and_marks_actual_target(self):
        self.check([scene(), scene(ally="bard"), scene(ally="bard", foe_at=(9, 9))], """
state.battle = battle;
battle.round_number = 2;
const top = subject => {
  const reading = currentReading(actor, subject, battle, actions);
  const entry = reading.entries[reading.first];
  assert.equal(entry.speaker, actor);
  return entry;
};
if (index === 0) {
  const first = top(actor);
  assert.match(first.text, /狂咬/);
  assert.equal(top(ally).text, first.text);
  assert.deepEqual(adviceHighlight(actor, false, first).cells, foe.occupied_cells);
} else {
  assert.doesNotMatch(top(actor).text, /双头蛇/);
}
""")

    def test_shared_target_and_clicked_ally_require_a_real_opportunity(self):
        self.check([scene()], """
assert.equal(hint().slot, 1);
assert.deepEqual(hint().cells, foe.occupied_cells);
assert.match(hint().text, /大牙.*火葬者.*2点剧毒.*双头蛇.*狂咬/);
assert.equal(hint(ally).teamwork, true);
assert.equal(hint(ally).slot, undefined);
for (const [unit, patch] of [[ally,{is_clone:true}], [ally,{cannot_use_skills:true}],
    [ally,{banished:true}], [ally,{occupied_cells:[]}], [ally,{skills:[]}],
    [foe,{mana:0}], [foe,{magic_immunity:true}], [foe,{statuses:[{name:'隐身'}]}],
    [action('python_big_fang'),{available:false}]]) {
  const original = {...unit};
  Object.assign(unit, patch);
  assert.equal(hint(ally), null);
  assert.doesNotMatch(hint().text, /双头蛇/);
  Object.assign(unit, original);
}
""")

    def test_close_counter_warning_belongs_only_to_current_range(self):
        self.check([scene(ally="bard"), scene(ally="bard", foe_at=(5, 3))], """
if (index === 0) {
  assert.match(hint().text, /反击.*还可普攻1次.*大牙/);
  battle.field_effects.push({name:'BP特殊模式：真男人模式'});
}
assert.doesNotMatch(hint().text, /反击/);
""")

    def test_no_shared_target_even_when_round_would_show_combo(self):
        self.check([scene(ally="bard"), scene(foe_at=(8, 8)), scene(ally_at=(9, 9)),
                    scene(ally_at=(2, 4)), scene(venom=4)], """
battle.round_number = 2;
assert.equal(hint().slot, 0);
assert.doesNotMatch(hint().text, /双头蛇/);
assert.equal(hint(ally), null);
if (!index) assert.match(hint().text, /普攻1次.*大牙/);
actions.actions = [];
assert.equal(hint(), null);
""")

    def test_marsh_uses_only_local_cells_and_snake_points(self):
        self.check([scene(foe_at=(5, 4), snakes=2), scene(foe_at=(5, 4), venom=2),
                    scene(foe_at=(6, 4), snakes=2), scene(foe="excel_r285", foe_at=(5, 4), snakes=2)], """
if (!index) {
  assert.equal(hint().slot, 2);
  assert.match(hint().text, /2点毒蛇.*毒性扩散/);
  action('python_poison_spread').available = false;
}
assert.notEqual(hint().slot, 2);
""")

    def test_completed_fang_locks_basic_attacks(self):
        self.check([scene(cast="python_big_fang")], """
assert.match(hint().text, /已用大牙.*不能普攻/);
assert.equal(hint(ally), null);
""")

    def test_bite_uses_venom_not_snake_points_and_caps_at_remaining_mana(self):
        self.check([scene("excel_r283", "bard", venom=2, snakes=3)], """
foe.mana = 0.5;
assert.match(hint().text, /2点剧毒.*最多吸0.5魔/);
action('double_snake_bite').available = false;
assert.equal(hint(), null);
action('double_snake_bite').available = true;
foe.mana = 0;
assert.equal(hint(), null);
""")

    def test_double_snake_prep_and_spray_follow_current_attack_budget(self):
        self.check([scene("excel_r283", "bard", snakes=1), scene("excel_r285", "bard"),
                    scene("excel_r285", "bard", cast="venom_spray")], """
if (index === 1) {
  assert.match(hint().text, /喷射.*自己/);
  action('venom_spray').available = false;
} else {
  assert.ok(hint().text.includes('普攻' + actions.attacks_left + '次'));
  assert.equal(hint().caption, index ? '额外普攻' : '普攻叠毒');
  action('attack').available = false;
}
assert.equal(hint(), null);
""")

    def test_king_aura_and_god_spending_exclude_venom(self):
        self.check([scene("excel_r282"), scene("excel_r286", snakes=2, venom=3),
                    scene("excel_r286", venom=3)], """
if (!index) {
  assert.match(hint().text, /毒蛇之牙.*少1守/);
  foe.stats.defense = 1;
  assert.match(hint().text, /自己.*普攻/);
} else if (index === 1) {
  assert.match(hint().text, /花1点.*黑蛇病.*攻2/);
  assert.deepEqual(hint().cells, foe.occupied_cells);
} else assert.doesNotMatch(hint().text, /黑蛇病/);
""")

    def test_enemy_warnings_check_range_cooldown_and_hidden_units(self):
        self.check([scene("bard", "fire_funeral", "excel_r285"),
                    scene("bard", "fire_funeral", "excel_r284"),
                    scene("bard", "fire_funeral", "excel_r283", venom=2)], """
const answer = hint(foe);
assert.equal(answer.tone, 'danger');
assert.match(answer.text, [/整次被取消/, /大牙.*不能回避/, /2点剧毒/][index]);
if (index < 2) {
  foe.skills.find(s => s.code === ['counter_fang','python_big_fang'][index]).cooldown_remaining = 1;
  assert.equal(hint(foe), null);
}
foe.statuses.push({name:'隐身'});
assert.equal(hint(foe), null);
""")

    def test_counter_fang_needs_an_attack_line_and_chain_window(self):
        self.check([scene("bard", "fire_funeral", "excel_r285", foe_at=(5, 4)),
                    scene("bard", "fire_funeral", "excel_r285")], """
if (index) battle.field_effects.push({name:'BP特殊模式：真男人模式'});
assert.equal(hint(foe), null);
if (!index) {
  battle.field_effects.push({name:'BP特殊模式：真回合制'});
  foe.statuses.push({name:'大羽毛扇封技'});
  assert.match(hint(foe).text, /反击毒牙/);
}
""")

    def test_sealed_active_skills_do_not_trigger_combo_or_threat(self):
        self.check([scene(), scene("bard", "fire_funeral", "excel_r284")], """
if (index) {
  foe.statuses.push({name:'大羽毛扇封技'});
  assert.equal(hint(foe), null);
} else {
  ally.statuses.push({name:'大羽毛扇封技'});
  assert.doesNotMatch(hint().text, /狂咬/);
}
""")
