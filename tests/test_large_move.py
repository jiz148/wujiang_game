"""Ordinary multi-cell movement in the player view. No server or AI worker."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.flying_dragon_ship import FlyingDragonShip
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


class LargeMoveTests(unittest.TestCase):
    def setUp(self):
        self.battle = create_battle(["excel_r101", "bard"], ["elite_soldier", "bard"])
        self.guard = next(u for u in self.battle.player_units(1) if u.hero_code == "excel_r101")
        self.enemy = next(u for u in self.battle.player_units(2) if u.hero_code == "elite_soldier")
        for unit in self.battle.all_units():
            unit.position = Position(0 if unit.player_id == 1 else 9, 9)
        self.guard.position, self.enemy.position = Position(2, 2), Position(8, 3)
        self.battle.configure_turn_order([self.guard.unit_id, self.enemy.unit_id])
        self.battle.start_current_turn()

    def check_ui(self, checks, actor=None):
        if not shutil.which("node"):
            self.skipTest("Node.js required to run the browser modules")
        view = battle_state_for_viewer(self.battle, 1)
        source = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {state} from './static/core/state.js';
import {selectedAction} from './static/tactical/vfx.js';
import {canCompleteTargetSelection as canStop, currentPreview as preview,
    movePathAnchorForClickedCell as click, movePathIndexForClickedCell as rewind,
    setStagedMovePath as stage, stagedMovePath} from './static/tactical/targeting.js';
const [id, battle] = JSON.parse(readFileSync(0, 'utf8'));
Object.assign(state, {battle, screen:'battle', room:{viewer_player_id:1},
    selectedUnitId:id, selectedActionCode:'move'});
const unit = battle.units.find(u=>u.id===id);
const action = selectedAction();
const p = (x,y) => ({x,y});
const direction = (dx,dy) => preview().largeMove.steps.find(s=>s.dx===dx && s.dy===dy);
""" + checks
        result = subprocess.run(
            ["node", "--input-type=module", "-e", source], cwd=ROOT,
            input=json.dumps([(actor or self.guard).unit_id, view]), capture_output=True,
            text=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_aim_right_from_centre_then_turn_without_reanchoring_the_payload(self):
        self.check_ui("""
assert.equal(preview().cellKeys.size,8);
assert.equal(preview().destinationCellKeys.size,0);
assert.equal(click(action,p(3,3)),null);
assert.equal(click(action,p(5,3)),null);
assert.deepEqual(click(action,p(4,3)),p(3,2));
assert.deepEqual(direction(1,0).anchor,p(3,2));
assert.equal(canStop(),false);
stage([click(action,p(4,3))]);
assert.equal(canStop(),true);
assert.equal(preview().destinationCellKeys.size,9);
assert(preview().destinationCellKeys.has('5,4'));
assert(!preview().destinationCellKeys.has('2,4'));
assert.equal(rewind(action,p(4,3)),-1);
stage([...stagedMovePath(),click(action,p(5,2))]);
assert.deepEqual(stagedMovePath(),[p(3,2),p(4,1)]);
stage(stagedMovePath().slice(0,-1));
assert.deepEqual(preview().largeMove.aim(preview().largeMove.head),p(4,3));
assert.deepEqual(unit.position,p(2,2));
state.room.viewer_ai_takeover = true;
assert(!preview().largeMove);
assert(!canStop());
state.room.viewer_ai_takeover = false;
state.room.replay = {available:true};
state.replayMode = true;
assert(!preview().largeMove);
assert(!canStop());
""")

    def test_ridden_mount_aims_from_free_cell_and_can_pick_up_rider_after_dismount(self):
        self.battle = create_battle("excel_r102", "excel_r364")
        rider = next(u for u in self.battle.player_units(1) if u.hero_code == "excel_r102")
        horse = self.battle.mounted_unit_for(rider)
        enemy = self.battle.player_units(2)[0]
        horse.position = rider.position = Position(2, 2)
        enemy.position = Position(6, 6)
        self.battle.configure_turn_order([rider.unit_id, enemy.unit_id])
        self.battle.start_current_turn()
        self.check_ui("""
assert.deepEqual(direction(1,0).point,p(3,3));
stage([click(action,p(3,3))]);
assert(canStop());
assert.deepEqual(stagedMovePath(),[p(3,2)]);
assert.deepEqual(unit.position,p(2,2));
""", horse)
        self.battle.perform_action({"type": "move", "unit_id": rider.unit_id, "x": 3, "y": 2})
        self.assertIsNone(self.battle.mounted_unit_for(rider))
        self.check_ui("""
assert.deepEqual(direction(1,0).point,p(3,2));
stage([click(action,p(3,2))]);
assert(canStop());
assert.deepEqual(stagedMovePath(),[p(3,2)]);
""", horse)

    def test_rock_soldier_can_confirm_the_last_step_at_the_edge(self):
        self.battle = create_battle("excel_r045", "excel_r160")
        rock = next(u for u in self.battle.player_units(1) if u.hero_code == "excel_r045")
        enemy = next(u for u in self.battle.player_units(2) if u.hero_code == "excel_r160")
        rock.position = Position(self.battle.width - 5, self.battle.height - 2)
        enemy.position = Position(self.battle.width - 2, self.battle.height - 1)
        self.battle.configure_turn_order([rock.unit_id, enemy.unit_id])
        self.battle.start_current_turn()
        rock.mana_points = 2
        self.battle.perform_action({"type": "skill", "unit_id": rock.unit_id,
                                    "skill_code": "rock_grow", "option_code": "se"})
        self.check_ui("""
const {renderTargetCompleteButton} = await import('./static/tactical/battle-ui.js');
const classes = new Set();
const button = {classList:{toggle:(key,on)=>on ? classes.add(key) : classes.delete(key)}};
globalThis.document = {getElementById:id=>id==='complete-targeting' ? button : null};
renderTargetCompleteButton();
assert(button.disabled);
const {width:w,height:h} = battle.board;
for(const x of [w-4,w-3,w-2]) {
  const step = click(action,p(x,h-3));
  assert(step);
  stage([...stagedMovePath(),step]);
}
assert.equal(preview().largeMove.steps.length,0);
assert.equal(preview().largeMove.canStop,true);
renderTargetCompleteButton();
assert.equal(button.textContent,'确认移动');
assert.equal(classes.has('hidden'),false);
assert.equal(button.disabled,false);
assert.deepEqual(preview().destinationCellKeys,
  new Set([w-2,w-1].flatMap(x=>[h-3,h-2].map(y=>[x,y].join(',')))));
""", rock)

    def test_crossing_is_not_a_stop_and_the_body_must_fit_at_the_edge(self):
        self.guard.position = Position(0, 0)
        self.enemy.position = Position(3, 1)
        self.check_ui("""
assert.equal(preview().largeMove.steps.length,3);
assert.equal(direction(-1,0),undefined);
for (let n=1; n<=4; n++) {
  const next = direction(1,0);
  assert.equal(next.canStop, n===4);
  stage([...stagedMovePath(),next.anchor]);
  assert.equal(canStop(),n===4);
}
assert.equal(preview().largeMove.steps.length,0);
assert.deepEqual(stagedMovePath().at(-1),p(4,0));
""")

    def test_ground_terrain_and_occupied_offsets_including_negative_and_even(self):
        self.battle.special_terrain_cells.add((5, 2))
        self.check_ui("""
assert.equal(unit.can_cross_terrain,false);
assert.equal(direction(1,0),undefined);
assert.equal(direction(0,1).canStop,true);
for(const [offsets,ref] of [
  [[p(0,0),p(0,1)],p(2,2)],
  [[p(0,0),p(1,0),p(0,1),p(1,1)],p(2,2)],
  [[p(0,0),p(-1,0),p(-2,0),p(-2,1)],p(1,2)],
]) {
  unit.footprint.offsets = offsets;
  unit.occupied_cells = offsets.map(o=>p(2+o.x,2+o.y));
  assert.deepEqual(preview().largeMove.aim(unit.position),ref);
  assert.deepEqual(click(action,p(ref.x,ref.y+1)),p(2,3));
  assert.equal(click(action,ref),null);
}
""")

    def test_only_viewers_own_units_receive_the_terrain_hint(self):
        ship = FlyingDragonShip(1)
        self.battle.summon_unit(ship, Position(5, 0), summoner=self.guard)
        before = self.battle.action_snapshot_for(self.guard)

        def unit_view(player):
            return next(u for u in battle_state_for_viewer(self.battle, player)["units"]
                        if u["id"] == ship.unit_id)

        self.assertTrue(unit_view(1)["can_cross_terrain"])
        self.assertNotIn("can_cross_terrain", unit_view(2))
        self.assertNotIn("can_cross_terrain", unit_view(None))
        self.assertEqual(before, self.battle.action_snapshot_for(self.guard))
        self.assertNotIn("can_cross_terrain", self.battle.to_public_dict()["units"][0])

    def test_flying_ship_can_continue_through_a_wall_but_must_clear_it_to_stop(self):
        self.guard.position = Position(1, 6)
        ship = FlyingDragonShip(1)
        self.battle.summon_unit(ship, Position(1, 1), summoner=self.guard)
        self.battle.blocked_cells.add((3, 2))
        # Summons move with the owner starting on its next turn.
        self.battle.perform_action({"type": "end_turn"})
        self.battle.perform_action({"type": "end_turn"})
        self.check_ui("""
assert.equal(unit.can_cross_terrain,true);
assert.deepEqual(preview().largeMove.aim(unit.position),p(1,2));
for (let x=2; x<=4; x++) {
  const step=direction(1,0);
  assert.deepEqual(step.anchor,p(x,1));
  stage([...stagedMovePath(),click(action,p(x,2))]);
  assert.equal(canStop(),x===4);
  assert.equal(preview().destinationCellKeys.size,6);
}
""", actor=ship)
        path = [Position(x, 1) for x in (2, 3, 4)]
        self.assertEqual(self.battle.explicit_path(ship, path, max_distance=4), [ship.position, *path])
