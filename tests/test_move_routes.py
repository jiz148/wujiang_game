"""Exercise player-only movement previews against real engine declarations."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.mechanics.element_hunter import PlantGrowthFieldEffect
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


@unittest.skipUnless(shutil.which("node"), "Node.js required for movement controls")
class MoveRouteTests(unittest.TestCase):
    def setup_board(self, code="excel_r025", start=(2, 2), enemy=(9, 9)):
        self.battle = Battle(width=10, height=10)
        self.actor = create_hero(code, 1)
        self.enemy = create_hero("elite_soldier", 2)
        self.battle.add_unit(self.actor, Position(*start))
        self.battle.add_unit(self.enemy, Position(*enemy))
        self.battle.configure_turn_order([self.actor.unit_id, self.enemy.unit_id])
        self.battle.start_battle()

    def check_ui(self, assertions):
        before = self.battle.action_snapshot_for(self.actor)
        self.assertNotIn("step_costs", before["actions"][0]["preview"]["selection"])
        view = battle_state_for_viewer(self.battle, 1)
        self.assertEqual(before, self.battle.action_snapshot_for(self.actor))
        self.assertNotIn("step_costs", json.dumps(battle_state_for_viewer(self.battle, None)))
        script = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {state} from './static/core/state.js';
import {selectedAction} from './static/tactical/vfx.js';
import {selectionBrush} from './static/tactical/selection-brush.js';
import {currentPreview as preview, stagedMovePath as path, setStagedMovePath as stage,
  canCompleteTargetSelection as ready, movePathAnchorForClickedCell as step} from './static/tactical/targeting.js';
const [id,battle] = JSON.parse(readFileSync(0,'utf8'));
Object.assign(state, {battle, screen:'battle', room:{viewer_player_id:1}, selectedUnitId:id, selectedActionCode:'move'});
const action = selectedAction();
const p = (x,y) => ({x,y});
const routes = () => preview().moveRoutes;
const planned = [...routes().values()].map(r => r.path);
assert(planned.length > 0);
assert.deepEqual(path(), []);
assert(!ready());
""" + assertions + """
console.log(JSON.stringify(planned));
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=ROOT, timeout=8,
            input=json.dumps([self.actor.unit_id, view]), capture_output=True, encoding="utf8",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in json.loads(result.stdout):
            queued = self.battle.build_queued_action(
                {"type": "move", "unit_id": self.actor.unit_id, "path": path})
            self.assertEqual(queued.payload["path"], path)

    def test_obstacles_waypoints_and_undo(self):
        self.setup_board()
        self.battle.blocked_cells.add((3, 2))
        self.check_ui("""
assert.equal(step(action,p(3,2)),null);
assert(!routes().has('3,2'));
const route = routes().get('5,2');
assert.equal(route.cost,3);
assert(!route.path.some(c => c.x===3 && c.y===2));
stage(route.path);
assert(ready());
assert.deepEqual(path().at(-1),p(5,2));
const brush = selectionBrush(action);
brush.apply(path().slice(0,-1));
assert.deepEqual(path(),route.path.slice(0,-1));
assert.deepEqual(step(action,p(5,2)),p(5,2));
brush.apply([]);
stage([step(action,p(2,3))]);
const via = routes().get('5,2');
assert.deepEqual(via.path[0],p(2,3));
assert.equal(via.cost,4);
assert(!routes().has('6,2'));
stage(via.path);
assert(ready());
assert.equal(routes().size,0);
planned.push(via.path);
state.room.viewer_ai_takeover = true;
stage([]);
assert.equal(routes().size,0);
assert(!ready());
""")

    def test_movement_cost_is_charged_when_leaving_a_field(self):
        self.setup_board()
        self.battle.add_field_effect(PlantGrowthFieldEffect(
            self.enemy.unit_id, [Position(2, 2), Position(3, 2)]))
        self.check_ui("""
const route = routes().get('5,2');
assert.equal(route.cost,4);
assert.equal(route.path.length,3);
assert.notDeepEqual(route.path[0],p(3,2));
stage([step(action,p(3,2))]);
assert.equal(preview().moveSpent,2);
assert(!routes().has('5,2'));
stage([...path(),step(action,p(4,2))]);
assert(ready());
assert.equal(preview().moveSpent,4);
assert.equal(step(action,p(5,2)),null);
stage([...path(),p(5,2)]);
assert(!ready());
""")

    def test_three_by_three_body_can_pass_through_but_not_land_on_an_enemy(self):
        self.setup_board("excel_r101", start=(0, 0), enemy=(3, 1))
        self.check_ui("""
assert(!routes().has('3,1'));
const route = routes().get('5,1');
assert.deepEqual(route.path,[p(1,0),p(2,0),p(3,0),p(4,0)]);
assert.deepEqual(route.anchor,p(4,0));
stage(route.path.slice(0,1));
assert(!ready());
assert.deepEqual(routes().get('5,1').path,route.path);
stage(route.path);
assert(ready());
assert.equal(preview().destinationCellKeys.size,9);
assert(preview().destinationCellKeys.has('6,2'));
stage(path().slice(0,-1));
assert(!ready());
assert.deepEqual(step(action,p(5,1)),p(4,0));
""")

    def test_charge_bonus_requires_a_straight_path_toward_the_enemy(self):
        self.setup_board("excel_r051", start=(1, 2), enemy=(9, 2))
        self.check_ui("""
const charge = routes().get('7,2');
assert.equal(charge.cost,6);
assert(charge.path.every(c => c.y===2));
stage([p(2,1)]);
assert(!routes().has('7,2'));
stage([p(2,1),p(3,2),p(4,2),p(5,2)]);
assert(ready());
assert.equal(step(action,p(6,2)),null);
""")
        # Wokin is 2×2, so the same patch slows two consecutive steps.
        self.battle.add_field_effect(PlantGrowthFieldEffect(
            self.enemy.unit_id, [Position(3, 2)]))
        self.check_ui("""
const detour = routes().get('4,2');
assert.equal(detour.cost,3);
stage([p(2,2),p(3,2),p(4,2)]);
assert.equal(preview().moveSpent,5);
assert(!ready());
""")
