"""Read-only support advice for the acting player's actual battle previews."""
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
from wujiang.tactical.heroes.disorder_wisp import BlindnessStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.snake_king import SnakeCounterStatus
from wujiang.tactical.heroes.special_force_energy import add_energy
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer
from wujiang.tactical.rooms.special_battle import apply_bp_special_modes


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class SupportAdviceTests(unittest.TestCase):
    def check(self, caster, target, script, *, gap=2, hp=.5, mana=1, points=0,
              blind=False, energy=0, dead=False, no_recovery=False):
        def hero(code):
            return create_hero(f"excel_r{code:03}" if isinstance(code, int) else code, 1)

        battle = Battle(width=14, height=12)
        actor, ally, enemy = hero(caster), hero(target), create_hero("ellie", 2)
        for unit, x in ((actor, 4), (ally, 4 + gap), (enemy, 12)):
            battle.add_unit(unit, Position(x, 4))
        battle.configure_turn_order([u.unit_id for u in (actor, enemy, ally)], starting_index=0)
        if no_recovery:
            apply_bp_special_modes(battle, ("no_recovery",))
        battle.start_battle()
        ally.current_hp, ally.current_mana, ally.mana_points = hp, mana, points
        if blind:
            ally.add_status(BlindnessStatus(), source=enemy)
        if energy:
            add_energy(actor, energy)
        if dead:
            actor.mana_points = 4
            if caster == 286:
                for _ in range(5):
                    actor.add_status(SnakeCounterStatus(), source=actor)
            ally.current_hp, ally.alive = 0, False
            battle.cleanup_dead_units()
        snapshot = battle_state_for_viewer(battle, 1)
        snapshot["test_ids"] = [actor.unit_id, ally.unit_id]
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { supportAdvice, revivalAdvice } from './static/tactical/advice/team-support.js';
const battle = JSON.parse(readFileSync(0, 'utf8'));
const units = battle.units;
const [actor, ally] = battle.test_ids.map(id => [...units, ...battle.destroyed_units].find(u => u.id === id));
const team = units.filter(u => u.player_id === 1 && !u.is_summon && !u.is_clone);
const actions = battle.active_units.find(a => a.unit_id === actor.id).actions;
const action = code => actions.actions.find(a => a.code === code);
const special = name => battle.field_effects.some(f => f.name.startsWith('BP特殊模式：') && f.name.includes(name));
function hint(...codes) {
  const before = JSON.stringify(battle);
  const available = actions.actions.filter(a => a.available && (!codes.length || codes.includes(a.code)));
  const result = (ally.alive ? supportAdvice : revivalAdvice)({actor, ally, actions, available, battle, units, team, special});
  assert.equal(JSON.stringify(battle), before);
  if (result) {
    assert.ok(result.priority > 0 && result.priority <= 98);
    assert.ok(result.cells.length);
  }
  return result;
}
""" + script],
            input=json.dumps(snapshot, ensure_ascii=False), cwd=ROOT, text=True,
            capture_output=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return battle, actor, ally

    def test_reversal_depends_on_skill_and_on_effective_race_or_attribute(self):
        self.check("bard", "ellie", r"""
assert.equal(hint().tone, 'danger');
assert.match(hint().text, /艾莉.*暗属性.*1\/4/);
ally.attribute = '光';
for (const race of ['灵体','恶魔']) {
  ally.race = race;
  assert.match(hint().text, new RegExp(race));
}
ally.race = '人类';
assert.match(hint('heal').text, /回1\/4血/);
ally.cannot_heal = true;
assert.equal(hint('heal'), null);
assert.match(hint().text, /洗礼/);
ally.magic_immunity = true;
assert.equal(hint('baptism'), null);
ally.attribute = '暗';
assert.equal(hint('heal').tone, 'danger');
action('heal').preview.target_unit_ids = [actor.id];
assert.equal(hint('heal'), null);
""")
        self.check(36, "ellie", r"""
assert.match(hint('punisher_heal').text, /艾莉.*回1\/4血.*回1魔/);
ally.cannot_heal = true;
assert.match(hint('punisher_heal').text, /回1魔/);
ally.mana = ally.max_mana;
assert.equal(hint('punisher_heal'), null);
""")
        self.check(109, "ellie", r"""
assert.equal(hint().tone, 'danger');
assert.match(hint().text, /回复.*1\/4/);
""")
        battle, actor, ally = self.check("bard", 365, r"""
assert.match(hint('heal').text, /影神周围9×9.*治疗/);
""")
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "target_unit_id": ally.unit_id, "skill_code": "heal"})
        self.assertEqual(ally.current_hp, .75)

    def test_points_are_distinct_from_mana_and_obey_skill_thresholds(self):
        self.check("bard", 45, r"""
assert.match(hint().text, /吟唱.*魔力点从0增到2.*巨大化/);
assert.deepEqual(hint().cells, ally.occupied_cells);
ally.mana_points = 2;
assert.equal(hint('chant'), null);
ally.mana_points = 0;
action('chant').available = false;
assert.equal(hint('chant'), null);
""", hp=1)
        self.check("bard", "blood_eater", r"""
assert.match(hint('chant').text, /从7增到8.*免疫技能伤害/);
ally.mana_points = 8;
assert.equal(hint('chant'), null);
""", points=7)
        self.check("bard", 363, r"""
assert.match(hint('chant').text, /血咒永久|血咒可以永久/);
""", points=1)

    def test_effect_immunity_is_distinct_from_friendly_magic_immunity(self):
        for target in (194, 217, 377):
            with self.subTest(target=target):
                self.check("bard", target, r"""
assert.ok(action('heal').preview.target_unit_ids.includes(ally.id));
assert.equal(hint(), null);
""")
        self.check("bard", 113, r"""
ally.magic_immunity = true;
assert.match(hint('heal').text, /回1\/4血/);
ally.mounted_on_unit_id = 'mount';
assert.equal(hint(), null);
""")

    def test_real_pattern_is_required_for_ground_recovery(self):
        self.check(54, "elite_soldier", r"""
const a = action('magus_emblem');
assert.deepEqual(a.preview.target_unit_ids, []);
const tip = hint('magus_emblem');
assert.match(tip.text, /纹章.*回满血.*回2魔/);
assert.ok(a.preview.selection.patterns.some(c => JSON.stringify(c) === JSON.stringify(tip.cells)));
assert.ok(tip.cells.some(p => p.x === ally.position.x && p.y === ally.position.y));
a.preview.selection.patterns = [[actor.position]];
assert.equal(hint('magus_emblem'), null);
""", mana=0)
        self.check(292, "elite_soldier", r"""
assert.match(hint().text, /神风.*回1\/4血/);
action('hysterical_god_wind').preview.selection.choices = [];
assert.equal(hint('hysterical_god_wind'), null);
""")

    def test_heal_ceilings_and_special_rules(self):
        self.check(294, "elite_soldier", r"""
assert.match(hint().text, /回满血.*回1魔/);
ally.mana = ally.max_mana;
ally.statuses.push({name:'炼狱之火伤口',unrecoverable_hp:.5});
assert.equal(hint(), null);
ally.statuses[ally.statuses.length-1].unrecoverable_hp = .25;
assert.match(hint().text, /回1\/4血/);
ally.statuses.push({name:'幻变魅影'});
assert.equal(hint().tone, 'danger');
""", gap=1)
        self.check(294, "elite_soldier", r"""
assert.equal(hint(), null);
""", gap=1, no_recovery=True)
        self.check(54, 373, r"""
assert.match(hint('recover_mana').text, /魔为0.*攻守速各加2.*降2/);
battle.field_effects.push({name:'光与暗之龙：暗态禁回魔',active:true});
assert.equal(hint('recover_mana'), null);
""", mana=0)

    def test_support_attacks_need_the_current_attack_preview(self):
        self.check(24, "ellie", r"""
assert.match(hint('attack').text, /普攻支援.*艾莉.*1\/4/);
action('attack').preview.allied_heal_target_ids = [];
assert.equal(hint('attack'), null);
""")
        self.check(31, "elite_soldier", r"""
assert.match(hint().text, /回1魔.*风壁/);
ally.mana = ally.max_mana;
assert.match(hint().text, /风壁/);
ally.statuses.push({name:'风壁计数点'});
assert.equal(hint(), null);
""")
        self.check(150, "elite_soldier", r"""
assert.match(hint().text, /普攻支援.*回1魔/);
action('attack').preview.target_unit_ids = [];
assert.equal(hint(), null);
""", gap=1)

    def test_rock_soldier_gains_attack_points_before_paying_heal_tax(self):
        for caster, expected in ((24, 3), (31, 4), (150, 4)):
            with self.subTest(caster=caster):
                battle, actor, ally = self.check(caster, 45, r"""
assert.match(hint('attack').text, /普攻支援.*岩石兵.*2魔力点/);
assert.equal(hint('attack').tone, 'support');
""", gap=1, points=2)
                battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                                       "target_unit_id": ally.unit_id})
                self.assertEqual(ally.mana_points, expected)

    def test_recovery_and_buff_disclose_actionable_thresholds(self):
        self.check(54, "elite_soldier", r"""
assert.match(hint('recover_mana').text, /回1魔.*0.5魔.*撤步射击/);
ally.cannot_use_skills = true;
assert.doesNotMatch(hint('recover_mana').text, /撤步射击/);
""", mana=0)
        self.check(295, 89, r"""
assert.match(hint().text, /攻、守、魔上限同值/);
ally.statuses.push({name:'凡人的施舍'});
assert.match(hint().text, /撤销/);
""")
        self.check(36, 334, r"""
assert.match(hint().text, /魂之竹光/);
ally.hp = .75;
assert.match(hint().text, /回满血.*致命伤/);
""", hp=.25)

    def test_personal_side_effects_and_costs(self):
        self.check(378, "elite_soldier", r"""
actor.race = '兽人';
assert.match(hint('secret_medicine').text, /兽人.*扣血/);
assert.match(hint('mind_supply').text, /兽人.*扣魔/);
actor.race = '人类';
assert.match(hint('secret_medicine').text, /回满血/);
""", gap=1)
        self.check(36, 378, r"""
ally.race = '兽人';
assert.equal(hint('punisher_heal').tone, 'danger');
ally.race = '人类';
assert.equal(hint('punisher_heal').tone, 'support');
""")
        self.check(144, "elite_soldier", r"""
assert.match(hint().text, /病医仪式.*1\/16/);
assert.match(hint('malicious_mana').text, /扣3魔/);
assert.match(hint('stimulant').text, /每个本人回合开始减1攻/);
""")
        self.check("blood_eater", "elite_soldier", r"""
assert.match(hint().text, /噬血之舞.*不能移动/);
""")

    def test_cleanse_uses_a_status_and_not_a_field_or_bare_flag(self):
        self.check(278, "elite_soldier", r"""
assert.match(hint().text, /净魂.*致盲/);
ally.statuses = [];
ally.cannot_move = true;
assert.equal(hint(), null);
""", blind=True)
        self.check(146, "elite_soldier", r"""
assert.match(hint().text, /净化.*飞行.*失去/);
ally.traits = [{name:"飞行"}, {name:"内部判定名"}];
assert.doesNotMatch(hint().text, /内部判定名/);
""")

    def test_family_synergies_are_actor_specific(self):
        self.check(312, 314, r"""
assert.match(hint('special_new_energy').text, /新能源.*深渊追猎/);
assert.match(hint('special_energy_exchange').text, /转给.*3点新能源.*相位转移/);
ally.status_effects.find(s => s.counter?.name === '新能源计数点').counter.value = 6;
assert.equal(hint(), null);
""", energy=3)
        self.check(154, 339, r"""
assert.match(hint().text, /龙吼。守.*半破魔/);
assert.match(hint('giant_regeneration').text, /1\/4血.*4次/);
actor.hp = .25;
assert.equal(hint('giant_regeneration'), null);
""")
        self.check(351, 45, r"""
assert.match(hint().text, /热导.*回1\/4血/);
action('heat_conduction').preview.selection.choices = [];
assert.equal(hint(), null);
""")

    def test_revive_previews_preserve_target_specific_landings(self):
        for caster, target, code in (("blood_eater", 45, "sacrifice_ritual"),
                                     (222, 225, "electronic_repair"), (125, 45, "spirit_medium"),
                                     (265, 61, "leopard_lotus"), (286, 285, "snake_rebirth"),
                                     (369, 367, "shadow_apocalypse")):
            with self.subTest(code=code):
                self.check(caster, target, r"""
const revive = actions.actions.find(a => a.preview.selection?.mode === 'revive_unit_cell');
const row = revive.preview.selection.candidates.find(c => c.id === ally.id);
assert.ok(hint().text.includes(ally.name.split('。').pop().replace('无名的岩石兵', '岩石兵')));
assert.deepEqual(hint().cells, row.cells);
row.cells = row.cells.slice(-1);
assert.deepEqual(hint().cells, row.cells);
ally.player_id = 2;
assert.equal(hint(), null);
ally.player_id = 1;
row.cells = [];
assert.equal(hint(), null);
""", dead=True)
