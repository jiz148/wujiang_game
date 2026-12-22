import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Unit, Stats, Position

class Piece(Unit):
    def __init__(self, name, team, reach=2):
        super().__init__(unit_id=name, player_id=team, name=name, title='', role='', attribute='',
                         race='', level=1, base_stats=Stats(attack=3, defense=3, speed=4 if team == 1 else 3, attack_range=reach, mana=1),
                         raw_skill_text='', raw_trait_text='')

    def build_skills(self):
        return []

    def build_traits(self):
        return []


def setup():
    b = Battle(width=10, height=10)
    actor = Piece("a", 1, 3)
    actor.set_footprint_offsets([(-1, 0), (0, 0), (-1, 1)])
    enemies = [Piece("b", 2, 4), Piece("c", 3), Piece("d", 2, 1)]
    enemies[0].set_footprint_offsets([(0, 0), (1, 0), (1, -1)])
    b.add_unit(actor, Position(3, 2))
    for unit, cell in zip(enemies, [(7, 2), (2, 6), (5, 4)]):
        b.add_unit(unit, Position(*cell))
    return b, actor, enemies

@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class MoveReachTests(unittest.TestCase):
    def check_js(self, script, **data):
        source = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {state} from './static/core/state.js';
import {moveReach, prepareMoveReach} from './static/tactical/move-reach.js';
const data = JSON.parse(readFileSync(0, 'utf8'));
const p = (x,y) => ({x,y});
const unit = (id,x,y,props={}) => ({id, player_id:2, position:p(x,y), stats:{attack_range:2}, ...props});
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", source + script], cwd=ROOT, input=json.dumps(data),
            timeout=8, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_all_legal_landings_match_engine_for_two_irregular_bodies(self):
        battle, actor, enemies = setup()
        battle.start_battle()
        actions = battle.action_snapshot_for(actor)
        board = dict(width=10, height=10)
        view = dict(board=board, units=[u.to_public_dict(battle) for u in [actor, *enemies]],
                    active_units=[dict(unit_id=actor.unit_id, actions=actions)])
        expected = []
        move = next(a for a in actions["actions"] if a["code"] == "move")
        for cell in move["preview"]["cells"]:
            actor.position = Position(**cell)
            expected.append(dict(
                cell=cell, targets=[e.unit_id for e in enemies if battle.attack_target_allowed(actor, e)[0]],
                threats=[e.unit_id for e in enemies if battle.attack_target_allowed(e, actor)[0]],
            ))
        self.assertGreater(len(expected), 20)
        self.check_js("""
state.battle = data.view;
const original = JSON.stringify(state.battle);
const plan = prepareMoveReach(state.battle.units[0]);
for (const {cell,targets,threats} of data.expected) {
  const result = plan(cell);
  assert.deepEqual(result.targets.sort(),targets);
  assert.deepEqual(result.threats.sort(),threats);
}
assert.equal(plan(p(0,0)), null);
assert.equal(plan(null), null);
assert.equal(JSON.stringify(state.battle),original);
""", view=view, expected=expected)

    def test_visibility_targetability_spent_actions_and_unpredictable_shapes(self):
        self.check_js("""
const actor = unit('a',0,0,{player_id:1});
const pos = p(2,2);
const statuses = [{name:'隐身'}];
const attack = {kind:'attack',code:'attack',available:true};
const actions = {attacks_left:1,actions:[attack]};
state.battle = {board:{width:8,height:8},active_units:[{unit_id:'a',actions}],units:[
  actor,unit('ally',2,1,{player_id:1}),unit('hidden',2,3,{statuses}),unit('banished',2,4,{banished:true}),
  unit('dead',2,0,{alive:false}),unit('attached',3,2,{occupied_cells:[]}),unit('skew',3,4),
  unit('revealed',1,2,{statuses,stealth_revealed:true,attacks_per_turn:1,attacks_used:1}),
  unit('immune',4,2,{cannot_be_targeted:true}),unit('disabled',3,3,{cannot_attack:true})]};
assert.deepEqual(moveReach(actor,pos),{targets:['revealed','disabled'],threats:['revealed','immune']});
actions.attacks_left = 0;
assert.deepEqual(moveReach(actor,pos),{targets:[],threats:['revealed','immune']});
actor.statuses = statuses;
assert.deepEqual(moveReach(actor,pos),{targets:[],threats:[]});
attack.preview = {cell_targeted_attack:true};
assert.equal(prepareMoveReach(actor),null);
""")

    def test_rider_and_mount_are_one_recipient_until_dismount(self):
        self.check_js("""
const rider = unit('r',1,1,{player_id:1,mounted_on_unit_id:'m'});
const mount = unit('m',1,1,{player_id:1,occupied_cells:[p(1,1),p(1,2)]});
const enemy = unit('e',3,2,{is_mount:true,ridden_by_unit_id:'er'});
const passenger = unit('er',3,2,{mounted_on_unit_id:'e'});
state.battle = {units:[rider,mount,enemy,passenger],board:{width:8,height:8}};
const plan = prepareMoveReach(rider);
assert.deepEqual(plan(p(1,1)),{targets:[],threats:['e','er']});
assert.deepEqual(plan(p(1,2)),{targets:['e'],threats:['e','er']});
assert.deepEqual(plan(p(1,3)),{targets:[],threats:[]});
rider.traits = [{name:'月下射术'}];
assert.deepEqual(moveReach(rider,p(1,3)).targets,['e','er']);
""")
