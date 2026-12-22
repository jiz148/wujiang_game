"""First-page choices in manual battles, including competing advice and ambiguous targets."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.flame_emissary import FlameGiantUnit
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def view(code, *others):
    game = Battle(width=10, height=10)
    actor = create_hero(code, 1)
    game.add_unit(actor, Position(3, 3))
    ids = [actor.unit_id]
    for other, team, x, y in others:
        unit = FlameGiantUnit(team) if other == "giant" else create_hero(other, team)
        game.add_unit(unit, Position(x, y))
        ids.append(unit.unit_id)
    game.configure_turn_order(ids)
    game.start_battle()
    result = battle_state_for_viewer(game, 1)
    result["ids"] = ids
    return result


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class AdvicePriorityTests(unittest.TestCase):
    def check(self, states, script):
        run = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {currentReading} from './static/tactical/hero-advice.js';
for (const [i, battle] of JSON.parse(readFileSync(0, 'utf8')).entries()) {
  const [actor, other, third] = battle.ids.map(id => battle.units.find(u => u.id === id));
  const actions = battle.active_units.find(a => a.unit_id === actor.id).actions;
  const action = code => actions.actions.find(a => a.code === code);
  function first(subject = actor) {
    const before = JSON.stringify(battle);
    const reading = currentReading(actor, subject, battle, actions);
    assert.equal(currentReading(actor, subject, battle, actions), reading);
    assert.equal(JSON.stringify(battle), before);
    assert.ok(reading.entries.length >= 3);
    const entry = reading.entries[reading.first];
    assert.ok(entry?.text);
    return entry;
  }
""" + script + "\n}"], cwd=ROOT, input=json.dumps(states, ensure_ascii=False),
            capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_same_round_and_same_attacker_with_different_targets(self):
        one = view("excel_r120", ("fire_funeral", 2, 4, 3))
        two = view("excel_r120", ("fire_funeral", 2, 4, 3), ("jade", 2, 4, 4))
        far = view("excel_r120", ("fire_funeral", 2, 8, 3))
        self.check([one, two, far, two], """
  if (i === 3) third.statuses.push({name:'隐身'});
  assert.equal(first().slot, [0,2,1,0][i]);
""")

    def test_free_summon_or_adjacent_giant_or_empty_pattern(self):
        solo = view("excel_r062", ("fire_funeral", 2, 7, 3))
        joint = view("excel_r062", ("fire_funeral", 2, 7, 3), ("giant", 1, 7, 4))
        self.check([solo, joint, solo, joint, joint], """
  if (i === 2) action('summon_flame_giant').mana_cost = 1;
  if (i === 3) action('passion_impact').available = false;
  if (i === 4) other.statuses.push({name:'隐身'});
  const tip = first();
  assert.equal(tip.slot, [2,1,0,2,2][i], tip.text);
""")

    def test_named_skills_use_live_target_availability_and_cooldowns(self):
        near = view("dark_human", ("fire_funeral", 2, 4, 3))
        far = view("dark_human", ("fire_funeral", 2, 9, 9))
        self.check([near, far, near, near, near], """
  if (i === 2) action('paralyzing_glove').cooldown_remaining = 1;
  if (i === 3) action('stealth').available = false;
  if (i === 4) other.statuses.push({name:'隐身'});
  const tip = first();
  assert.equal(tip.slot, i === 0 ? 0 : 1, tip.text);
""")

    def test_enemy_and_team_warnings_beat_general_actions(self):
        self.check([view("dark_human", ("fire_funeral", 2, 4, 3))] * 3, """
  if (i === 1) other.total_shields = 1;
  if (i === 2) other.physical_immunity = true;
  const tip = first(other);
  assert.equal(tip.speaker, actor);
  assert.match(tip.text, [/反击.*攻4.*守/, /盾/, /物免/][i]);
""")
        self.check([view("bard", ("excel_r045", 1, 4, 3), ("fire_funeral", 2, 9, 9))], """
  other.mana_points = 2;
  other.hp = 0.5;
  const tip = first();
  assert.match(tip.text, /2魔力点.*回血.*巨大化/);
  assert.ok(tip.teamwork);
  assert.equal(first(other).speaker, actor);
""")

    def test_mechanic_warning_beats_basic_attack_and_preserves_paging(self):
        self.check([view("excel_r045", ("fire_funeral", 2, 4, 3))], """
  actor.mana_points = 2;
  const tip = first();
  assert.match(tip.text, /暂时不能巨大化/);
  const pages = currentReading(actor, actor, battle, actions).entries;
  assert.deepEqual(pages.map(e => e.slot), [0,1,2]);
  assert.equal(pages[1], tip);
""")

    def test_field_suppression_overrides_snake_traits_on_both_sides(self):
        self.check([view("excel_r285", ("excel_r269", 2, 3, 4)),
                    view("fire_funeral", ("excel_r285", 2, 5, 3), ("excel_r269", 1, 5, 4))], """
  const tip = first(i ? other : actor);
  assert.match(tip.text, /紧挨刀锋剑士.*特性暂时不生效/);
  assert.doesNotMatch(tip.text, /多.*普攻/);
""")

    def test_fallback_without_action_evidence(self):
        self.check([view("dark_human", ("fire_funeral", 2, 4, 3))], """
  battle.round_number = 3;
  actions.actions = [];
  assert.equal(first().slot, 2);
""")
