"""Public snapshot regressions for mounts, summons and shared resources."""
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
from wujiang.tactical.heroes.dios_floating_cannon import DiosFloatingCannon
from wujiang.tactical.heroes.flame_manager import ChimeraSummon
from wujiang.tactical.heroes.flying_dragon_ship import FlyingDragonShip
from wujiang.tactical.heroes.guardian_disha import DishaGuardian
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.mipa import MipaCopy
from wujiang.tactical.heroes.phoenix import PhoenixGargoyle
from wujiang.tactical.heroes.ranger import RangerClone
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def scene(actor_code, ally_code, x=3, y=2):
    battle = Battle(width=12, height=12)
    actor = create_hero(actor_code, 1)
    ally = create_hero(ally_code, 1)
    enemy = create_hero("ellie", 2)
    for unit, p in ((actor, (2, 2)), (ally, (x, y)), (enemy, (9, 8))):
        battle.add_unit(unit, Position(*p))
    battle.configure_turn_order([u.unit_id for u in (actor, enemy, ally)], starting_index=0)
    battle.start_battle()
    return battle, actor, ally


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class LinkAdviceTests(unittest.TestCase):
    def check(self, battle, actor, ally, script):
        snapshot = battle_state_for_viewer(battle, 1)
        snapshot["test_ids"] = [actor.unit_id, ally.unit_id]
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { linkAdvice } from './static/tactical/advice/team-links.js';
import { teamworkAdvice } from './static/tactical/advice/teamwork.js';
import { planMove } from './static/tactical/move-routes.js';
const battle = JSON.parse(readFileSync(0,'utf8'));
const units = battle.units;
const [actor, ally] = battle.test_ids.map(id => units.find(u => u.id === id));
const actions = battle.active_units.find(e => e.unit_id === actor.id).actions;
const action = code => actions.actions.find(a => a.code === code);
const teamHint = (partner = ally) => teamworkAdvice(actor, partner, battle, actions);
const team = units.filter(u => !u.is_summon && !u.is_clone && u.player_id === actor.player_id);
const has = (cells, p) => cells.some(q => p.x === q.x && p.y === q.y);
const stops = () => {
  const move = action('move');
  if (!move?.available) return [];
  const plan = planMove(move.preview, actor.position, []);
  return [...plan.steps, ...plan.routes.values()].filter(n => n.canStop
    && !units.some(u => has(u.occupied_cells, n.anchor)));
};
const hint = (partner = ally, mode = '') => {
  const before = JSON.stringify(battle);
  const available = actions.actions.filter(a => a.available);
  const cue = linkAdvice({actor, ally:partner, team, units, battle, actions, available, stops,
    special:name => name === mode});
  assert.equal(JSON.stringify(battle), before);
  if (cue) {
    assert.ok(cue.cells.length && cue.caption && cue.text);
    assert.ok(Number.isInteger(cue.priority));
  }
  return cue;
};
assert.equal(hint(units.find(u => u.player_id === 2)), null);
""" + script],
            cwd=ROOT, input=json.dumps(snapshot, ensure_ascii=False), text=True,
            encoding="utf-8", capture_output=True, timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_ordinary_move_requires_legal_final_anchor_and_open_seat(self):
        for actor, ally, expected in (("chanter", "excel_r103", "技能来源"),
                                      ("excel_r233", "excel_r154", "自然回复")):
            with self.subTest(actor=actor):
                self.check(*scene(actor, ally), """
const move = action('move');
assert.equal(hint().tone, 'move');
assert.ok(hint().cells.every(p => has(move.preview.cells,p) && has(ally.occupied_cells,p)));
assert.ok(hint().text.includes('%s'));
ally.ridden_by_unit_id = 'other';
assert.equal(hint(), null);
ally.ridden_by_unit_id = null;
actions.can_move = false;
assert.equal(hint(), null);
actions.can_move = true;
move.preview.cells = move.preview.cells.filter(p => !has(ally.occupied_cells,p));
assert.equal(hint(), null);
""" % expected)

    def test_demon_can_pick_up_a_mage_with_a_non_anchor_square(self):
        self.check(*scene("excel_r103", "ellie", 4), """
assert.match(hint().text, /载上艾莉/);
assert.ok(has(hint().cells, {x:3,y:1}));
for (const cell of hint().cells) {
  assert.ok(has(action('move').preview.cells,cell));
  assert.ok(has(actor.footprint.offsets,{x:4-cell.x,y:2-cell.y}));
}
action('move').preview.selection.step_costs = {};
assert.equal(hint(), null);
""")

    def test_mounted_mage_uses_public_effect_source(self):
        battle, actor, ally = scene("chanter", "excel_r103")
        battle.move_unit(actor, Position(3, 2))
        self.assertIs(battle.mounted_unit_for(actor), ally)
        self.check(battle, actor, ally, """
assert.match(hint().text, /选择魔人作为技能来源/);
for (const a of actions.actions) delete a.effect_source_options;
assert.notEqual(hint()?.caption, '借身施法');
""")

    def test_ship_crew_and_departure_use_ship_and_legal_endpoints(self):
        for code in ("excel_r333", "excel_r328"):
            battle, actor, ally = scene(code, "bard", 7)
            ship = FlyingDragonShip(1)
            battle.summon_unit(ship, Position(3, 2), summoner=ally)
            if code == "excel_r333":
                self.check(battle, actor, ship, """
assert.match(hint().text, /炮手.*2×2/);
assert.ok(hint().cells.every(p => has(ally.occupied_cells,p)));
""")
            else:
                self.check(battle, actor, ship, """
const move = action('departure_signal');
assert.deepEqual(hint().cells,move.preview.cells);
assert.match(hint().text,/直行5格/);
move.preview.target_unit_ids = [];
assert.notEqual(hint()?.caption,'启航落点');
""")

    def test_waltz_anchors_must_place_mount_next_to_ally(self):
        self.check(*scene("excel_r261", "bard", 5, 5), """
const move = action('battle_waltz');
const mount = units.find(u => u.id === actor.mounted_on_unit_id);
assert.match(hint().text,/速加2/);
for (const {x,y} of hint().cells) {
  assert.ok(has(move.preview.cells,{x,y}));
  assert.equal(Math.min(...mount.footprint.offsets.map(p =>
    Math.max(Math.abs(x+p.x-5), Math.abs(y+p.y-5)))),1);
}
assert.equal(hint(ally,'来把快速'),null);
move.available = false;
assert.equal(hint(),null);
""")

    def test_equipment_contract_and_mirror_need_actual_targets(self):
        for code, effect in ((25, "代行契约"), (85, "思想速写"), (109, "灵巧把戏"), (121, "主动技能"),
                             (208, "现血"), (273, "振翅"), (341, "反伤"), (342, "普攻"), (343, "散开")):
            with self.subTest(code=code):
                self.check(*scene(f"excel_r{code:03}", "bard"), """
assert.ok(hint().text.includes('%s'));
assert.deepEqual(hint().cells,ally.occupied_cells);
for (const a of actions.actions) a.preview.target_unit_ids = [];
assert.equal(hint(),null);
""" % effect)

    def test_ed_warning_follows_visible_host_status_even_without_body_cells(self):
        battle, actor, ed = scene("bard", "excel_r208")
        ed.get_skill("ed_possess").execute(battle, ed, {"target_unit_id": actor.unit_id})
        self.check(battle, actor, ed, """
assert.deepEqual(ally.occupied_cells,[]);
assert.equal(hint().tone,'danger');
assert.match(hint().text,/当前血量.*减半/);
assert.deepEqual(teamHint(), hint());
ally.statuses.find(s => s.name === '埃德附体').host_id = 'different';
assert.equal(hint(),null);
""")

    def test_ed_can_leave_the_host_only_on_available_landing_cells(self):
        battle, ed, actor = scene("excel_r208", "bard")
        ed.get_skill("ed_possess").execute(battle, ed, {"target_unit_id": actor.unit_id})
        self.check(battle, ed, actor, """
assert.deepEqual(actor.occupied_cells,[]);
assert.deepEqual(teamHint().cells,action('ed_detach').preview.cells);
assert.match(teamHint().text,/解除附体/);
action('ed_detach').available = false;
assert.equal(hint(),null);
""")

    def test_sacrifice_and_fusion_costs_in_regular_and_sudden_death_battles(self):
        for code, ally, skill, effect in (
            (239, "excel_r241", "hell_shuffle", "0魔回场"),
            (241, "excel_r239", "hell_feast", "0魔回场"),
            (220, "bard", "hell_resentment", "直接破坏"),
            (340, "bard", "brutal_policy", "本场"),
            (308, "bard", "demon_link", "攻和速"),
            (223, "excel_r225", "electronic_fusion", "宿主被破坏"),
        ):
            with self.subTest(code=code):
                self.check(*scene(f"excel_r{code:03}", ally, 4 if code in (223, 340) else 3), """
const use = action('%s');
assert.ok(hint().text.includes('%s'));
if (use.code.startsWith('hell_')) {
  battle.field_effects.push({name:'BP特殊模式：骤死模式'});
  assert.equal(teamHint().caption,'骤死风险');
}
use.preview.target_unit_ids = [];
assert.equal(hint(),null);
""" % (skill, effect))

    def test_equipment_and_chimera_are_placed_on_adjacent_summon_cells(self):
        for actor, ally, code in (("excel_r033", "ellie", "summon_mage_cloak"),
                                  ("excel_r311", "soul_wraith", "forge_gallban"),
                                  ("excel_r322", "fire_funeral", "chimera")):
            with self.subTest(actor=actor):
                self.check(*scene(actor, ally, 4), """
const fields = action('%s').preview.cells;
assert.ok(hint().cells.every(p => has(fields,p) && p.x === 3));
ally.mounted_on_unit_id = 'somewhere';
assert.equal(hint(),null);
""" % code)

    def test_similarly_named_experiments_and_ancient_fusion(self):
        self.check(*scene("ellie", "bard"), """
assert.match(hint().text,/全能力加2.*死亡/);
action('experiment').available = false;
assert.equal(hint(), null);
""")
        self.check(*scene("excel_r338", "bard", 4), """
assert.match(hint().text,/实验体.*不能施放/);
const option = action('experiment').preview.selection.candidates.find(c => c.id === ally.id);
assert.deepEqual(hint().cells, option.cells);
option.cells = [];
assert.equal(hint(), null);
""")
        self.check(*scene("excel_r089", "excel_r249", 4), """
assert.match(hint().text, /融合.*破坏我/);
assert.match(hint(ally,'骤死模式').text, /立即落败/);
action('ancient_fusion').preview.selection.skills = [];
assert.equal(hint(),null);
""")

    def test_friendly_dispel_and_wind_only_flag_affected_mount(self):
        for code in ("excel_r031", "excel_r028"):
            battle, actor, rider = scene(code, "dragon_rider", 4)
            self.check(battle, actor, battle.mounted_unit_for(rider), """
assert.equal(hint().tone, 'danger');
assert.match(hint().text,/破坏我方龙/);
assert.deepEqual(hint().cells, ally.occupied_cells);
assert.deepEqual(teamHint(), hint());
if (action('gale')) {
  assert.match(hint().text,/向右/);
  action('gale').preview.pattern_destinations = [];
} else action('natsume_dispel').preview.cells = [];
assert.equal(hint(),null);
""")

    def test_mipa_bridge_and_friendly_interference_distinguish_ordinary_clones(self):
        battle, actor, teammate = scene("excel_r294", "bard", 7)
        copy = MipaCopy(1, actor)
        battle.summon_unit(copy, Position(4, 2), summoner=actor)
        self.check(battle, actor, copy, """
assert.match(hint().text,/三人.*合守/);
assert.ok(hint().cells.every(p => p.x === 3 && has(action('mipa_clone').preview.cells,p)));
action('move').available = action('mipa_clone').available = false;
assert.match(hint().text,/共用魔/);
ally.is_clone = true;
assert.equal(hint(),null);
""")
        battle, actor, ally = scene("excel_r094", "bard", 7)
        clone = StandardCloneSummon(1, ally)
        battle.summon_unit(clone, Position(3, 3), summoner=ally)
        self.check(battle, actor, clone, """
assert.match(hint().text,/干扰.*分身/);
action('interference').preview.target_unit_ids = [];
assert.equal(hint(),null);
""")

    def test_friendly_buff_dissolves_a_clone_but_not_a_ranger_clone(self):
        battle, actor, ally = scene("bard", "excel_r107", 6)
        for clone_type in (StandardCloneSummon, RangerClone):
            clone = clone_type(1, ally)
            battle.summon_unit(clone, Position(3, 2 if clone_type is RangerClone else 3), summoner=ally)
            self.check(battle, actor, clone, """
assert.ok(action('defend_twice').preview.target_unit_ids.includes(ally.id));
if (ally.traits.some(t => t.name === '游侠分身抗术')) {
  assert.equal(hint(),null);
} else {
  assert.match(teamHint().text,/分身.*消散/);
}
""")

    def test_red_dragon_end_turn_uses_its_whole_body(self):
        self.check(*scene("excel_r111", "bard", 5, 6), """
assert.match(hint().text,/红龙炎域/);
assert.deepEqual(teamHint().cells,ally.occupied_cells);
ally.occupied_cells = [{x:5,y:7}];
assert.equal(hint(),null);
""")

    def test_guardian_distance_and_visible_summon_auras(self):
        battle, actor, teammate = scene("excel_r344", "bard", 6, 6)
        guardian = DishaGuardian(1)
        battle.summon_unit(guardian, Position(8, 2), summoner=actor)
        self.check(battle, actor, guardian, """
assert.match(hint().text,/超过6格/);
assert.ok(hint().cells.every(p => has(action('move').preview.cells,p) && p.x < 2));
""")
        for actor_code, summon, text in (("bard", PhoenixGargoyle, "回1魔"),
                                         ("excel_r025", ChimeraSummon, "减1攻"),
                                         ("bard", DiosFloatingCannon, "多费1魔")):
            with self.subTest(summon=summon):
                battle, actor, teammate = scene(actor_code, "ellie", 7)
                actor.current_mana = 1
                unit = summon(1)
                battle.summon_unit(unit, Position(3, 3), summoner=teammate)
                self.check(battle, actor, unit, """
assert.ok(hint().text.includes('%s'));
ally.traits = [];
assert.equal(hint(),null);
""" % text)
