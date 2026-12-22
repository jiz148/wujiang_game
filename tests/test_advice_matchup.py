"""Compare manual-turn advice to public action previews before and after moving."""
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


def duel(actor_code="fire_funeral", enemy_code="ellie", x=3, y=3):
    battle = Battle(width=10, height=10)
    actor = create_hero(actor_code, 1)
    enemy = create_hero(enemy_code, 2)
    battle.add_unit(actor, Position(2, 3))
    battle.add_unit(enemy, Position(x, y))
    battle.configure_turn_order([actor.unit_id, enemy.unit_id])
    battle.start_battle()
    return battle, actor


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class AdviceMatchupTests(unittest.TestCase):
    def check(self, battle, script=""):
        prefix = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {state} from './static/core/state.js';
import {matchupAdvice} from './static/tactical/advice/matchup.js';
import {currentReading} from './static/tactical/hero-advice.js';
const b = state.battle = JSON.parse(readFileSync(0, 'utf8'));
const actor = b.units.find(u => u.player_id === 1), enemy = b.units.find(u => u.player_id === 2);
const bundle = b.active_units.find(u => u.unit_id === actor.id).actions;
const attack = bundle.actions.find(a => a.code === 'attack');
const move = bundle.actions.find(a => a.code === 'move');
const read = () => matchupAdvice(actor, enemy, b, bundle);
const before = JSON.stringify(b), hint = read();
if (enemy.hero_code === 'ellie' && hint?.ward) {
  const reading = currentReading(actor, enemy, b, bundle);
  assert.equal(reading.entries.length, 3);
  assert.equal(reading.entries[reading.first].text, hint.text);
}
assert.equal(JSON.stringify(b), before);
console.log(JSON.stringify(hint));
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", prefix + script], cwd=ROOT,
            input=json.dumps(battle_state_for_viewer(battle, 1)), capture_output=True,
            text=True, encoding="utf-8", timeout=12,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_ellie_approach_then_attack_and_ward(self):
        battle, actor = duel(x=6)
        hint = self.check(battle)
        self.assertEqual(hint["tone"], "move")
        self.assertIn("走2步", hint["text"])
        self.assertIn("先用主动技能，这回合就伤不到对方", hint["text"])
        self.assertNotIn("技能后免伤", hint["text"])
        self.assertCountEqual(hint["cells"], [{"x": 4, "y": y} for y in (1, 3, 5)])
        for p in hint["cells"]:
            # Confirm each advertised stop by actually walking there.
            battle, actor = duel(x=6)
            battle.move_unit(actor, Position(**p))
            after = self.check(battle)
            self.assertEqual(after["tone"], "attack")
            self.assertIn("先普攻", after["text"])
            self.assertNotIn("技能后免伤", after["text"])
        actor.performed_active_skill = True
        ward = self.check(battle)
        self.assertEqual(ward["tone"], "danger")
        self.assertIn("已用过主动技能", ward["text"])
        self.assertNotIn("技能后免伤", ward["text"])
        self.assertEqual(ward["cells"], [])

    def test_alignment_stops_costs_and_missing_previews(self):
        battle, _ = duel(x=4, y=4)
        self.check(battle, """
assert.match(hint.text, /未对齐.*走1步/);
assert.equal(hint.cells.length, 4);
move.preview.cells = [{x:3, y:3}];
assert.deepEqual(read().cells, move.preview.cells);
const costs = move.preview.selection.step_costs;
costs['2,3'][5] = 2;
assert.match(read().text, /走1步.*耗2移动力/);
delete move.preview.selection.step_costs;
assert.deepEqual(read().cells, []);
move.preview.selection.step_costs = costs;
actor.statuses.push({name:'致盲'});
actor.mana = 1;
assert.match(read().text, /魔力不足/);
assert.deepEqual(read().cells, []);
actor.mana = 2;
assert.equal(read().tone, 'move');
attack.preview.attack_guide.origins = [{x:0,y:0}];
assert.deepEqual(read().cells, []);
attack.preview.attack_guide.rejected[enemy.id] = '当前必须先攻击指定目标。';
assert.match(read().text, /先攻击指定目标/);
assert.deepEqual(read().cells, []);
""")

    def test_large_body_uses_click_reference_and_legal_enemy_squares(self):
        battle, actor = duel("excel_r101", x=7)
        hint = self.check(battle)
        self.assertIn({"x": 4, "y": 4}, hint["cells"])
        self.assertIn("走1步", hint["text"])
        battle.move_unit(actor, Position(3, 3))  # 3x3 reference is anchor + (1,1).
        self.assertEqual(self.check(battle)["tone"], "attack")
        battle, _ = duel(enemy_code="excel_r101", x=4)
        self.check(battle, """
assert.deepEqual(hint.cells, attack.preview.cells);
assert.ok(hint.cells.length < enemy.occupied_cells.length);
assert.doesNotMatch(hint.text, /击破/);
""")

    def test_stealth_shared_landing_and_rider_do_not_promise_a_hit(self):
        battle, _ = duel(x=5)
        self.check(battle, """
assert.deepEqual(hint.cells, [{x:3, y:3}]);
actor.statuses.push({name:'隐身'});
b.units.push({id:'friend', player_id:1, position:{x:3,y:3}});
assert.ok(!read().cells.some(p => p.x === 3 && p.y === 3));
enemy.mounted_on_unit_id = 'mount';
assert.equal(read().tone, 'danger');
assert.match(read().text, /坐骑/);
assert.deepEqual(read().cells, []);
""")

    def test_damage_is_conditional_and_shield_piercing_is_explicit(self):
        rock, _ = duel(enemy_code="excel_r045")
        self.check(rock, """
assert.match(hint.text, /满血.*半血/);
assert.doesNotMatch(hint.text, /击破/);
enemy.hp = 0.5;
assert.doesNotMatch(read().text, /满血/);
""")
        battle, _ = duel(enemy_code="excel_r354")
        self.check(battle, """
assert.match(hint.text, /有机会击破/);
enemy.traits.push({variable_damage:true});
assert.doesNotMatch(read().text, /击破/);
enemy.traits.pop();
actor.stats.attack = 1;
enemy.stats.defense = 4;
enemy.hp = 0.063;
assert.match(read().text, /攻1对守4/);
assert.doesNotMatch(read().text, /击破/);
enemy.total_shields = 1;
actor.traits.push({name:'普攻破魔'});
assert.match(read().text, /破魔.*穿盾/);
actor.traits.pop();
actor.traits.push({name:'普攻附效破魔'});
assert.doesNotMatch(read().text, /能穿盾/);
enemy.physical_immunity = true;
assert.match(read().text, /物免/);
enemy.magic_immunity = true;
assert.match(read().text, /无敌/);
""")

    def test_no_targets_by_inference_or_from_other_attacks(self):
        battle, _ = duel(enemy_code="excel_r354")
        self.check(battle, """
bundle.attacks_left = 0;
assert.equal(read().tone, 'danger');
const variant = {...attack, is_attack_variant:true, code:'extra', name:'额外一击', attack_use_cost:0};
bundle.actions.push(variant);
assert.match(read().text, /额外一击.*不占普攻次数/);
assert.doesNotMatch(read().text, /击破/);
variant.preview = {...attack.preview, cell_targeted_attack:true};
assert.equal(read(), null);
variant.preview = {...attack.preview, requires_target:false};
assert.equal(read(), null);
variant.preview = {...attack.preview, target_unit_ids:[]};
assert.equal(read(), null);
variant.preview = {...attack.preview, cells:[]};
assert.equal(read(), null);
bundle.attacks_left = 1;
enemy.statuses.push({name:'隐身'});
assert.equal(read(), null);
enemy.stealth_revealed = true;
assert.equal(read().tone, 'attack');
enemy.player_id = actor.player_id;
assert.equal(read(), null);
""")
