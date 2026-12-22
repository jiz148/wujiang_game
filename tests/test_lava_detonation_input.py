"""R149 player controls after a dragon hawk attack and a stone monkey swap."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.lava_valley_rider import owned_lava_points
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.stone_monkey import StoneMonkeyAttackClone
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


class LavaDetonationInputTests(unittest.TestCase):
    def setUp(self):
        b = self.battle = Battle(width=10, height=10)
        r = self.rider = create_hero("excel_r149", 1)
        m = self.monkey = create_hero("excel_r067", 2)
        b.add_unit(r, Position(6, 0))
        b.add_unit(m, Position(5, 0))
        b.configure_turn_order([r.unit_id, m.unit_id])
        b.start_battle()
        self.hawk = b.mounted_unit_for(r)
        r.current_mana = 0
        b.perform_action(dict(type="skill", unit_id=r.unit_id, skill_code="lava_spray"))
        self.settle()
        for _ in range(3):
            b.perform_action(dict(type="attack", unit_id=self.hawk.unit_id,
                                  target_unit_id=m.unit_id, x=5, y=0))
            self.settle()

    def settle(self):
        while self.battle.pending_chain:
            self.battle.perform_action({"type": "chain_skip"})

    def test_visible_clone_counters_do_not_multiply_or_lose_marks(self):
        b, r, m = self.battle, self.rider, self.monkey
        trait = next(t for t in m.traits if isinstance(t, StoneMonkeyAttackClone))
        with patch.object(b, "optional_position_choice", side_effect=["7,0", "5,1", "7,1"]), \
                patch.object(b, "roll_chance", return_value=True), \
                patch.object(b, "choose_random", side_effect=lambda units, **kw: units[-1]):
            for _ in range(3):
                trait.on_basic_attack_finished(b, m, {}, [], False)
        self.assertNotEqual(m.position, Position(5, 0))
        view = battle_state_for_viewer(b, 1)
        enemies = [u for u in view["units"] if u["player_id"] == 2]
        self.assertEqual([sum(s["name"] == "熔岩计数点" for s in u["statuses"])
                          for u in enemies], [3, 3, 3, 3])
        bundle = next(u for u in view["active_units"] if u["unit_id"] == r.unit_id)
        action = next(a for a in bundle["actions"]["actions"] if a["code"] == "lava_detonate")
        self.assertTrue(action["available"])
        self.assertEqual(action["preview"]["resource_label"], "3枚")
        b.perform_action(dict(type="skill", unit_id=r.unit_id, skill_code=action["code"]))
        for _ in range(3):
            b.perform_action(dict(type="damage_choice", unit_id=r.unit_id,
                                  target_unit_id=b.pending_damage_choice["options"][0]))
        self.assertIsNotNone(b.pending_chain)
        self.settle()
        self.assertFalse(owned_lava_points(b, r))
        self.assertFalse(m.alive)

    @unittest.skipUnless(shutil.which("node"), "Node.js required for the player view")
    def test_only_the_rider_can_select_and_submit_detonation(self):
        script = r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {registerHooks} from "node:module";
registerHooks({resolve(specifier, context, next) {
  const result = next(specifier, context);
  if (!context.parentURL?.endsWith("/room-api.js") || !result.url.endsWith("/core/render.js")) return result;
  const stub = "export * from " + JSON.stringify(result.url) + "; export function render(){}";
  return {url:"data:text/javascript," + encodeURIComponent(stub), shortCircuit:true};
}});
const {state} = await import("./static/core/state.js");
const {displayActions} = await import("./static/tactical/vfx.js");
const {onActionClick} = await import("./static/tactical/room-api.js");
const {syncSelectedUnitAfterStateChange} = await import("./static/tactical/session.js");
const battle = JSON.parse(readFileSync(0,"utf8"));
const hawk = battle.units.find(u => u.is_mount);
const owner = battle.active_units.find(u => u.unit_id === hawk.mount_owner_id);
const skill = owner.actions.actions.find(a => a.code === "lava_detonate");
Object.assign(state,{screen:"battle",room:{viewer_player_id:1},battle,selectedUnitId:hawk.id});
syncSelectedUnitAfterStateChange();
assert.equal(state.selectedUnitId,hawk.id);
const button = () => displayActions().find(a => a.code === skill.code);
assert.equal(button(),undefined);
state.selectedUnitId = owner.unit_id;
assert.equal(button().preview.resource_label,"3枚");
skill.available = false;
assert.equal(button(),undefined);
skill.available = true;
const bundles = battle.active_units;
battle.active_units = bundles.filter(u => u !== owner);
assert.equal(button(),undefined);
battle.active_units = bundles;
let sent;
globalThis.fetch = async (url, request) => {
  sent = JSON.parse(request.body).action;
  state.playerToken = "left"; // Discard the mock response before rendering.
  return {ok:true,text:async () => "{}"};
};
onActionClick(button());
assert.deepEqual(sent,{type:"skill",unit_id:owner.unit_id,skill_code:skill.code});
console.log(JSON.stringify(sent));
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script], timeout=10,
            cwd=Path(__file__).resolve().parents[1], input=json.dumps(battle_state_for_viewer(self.battle, 1)),
            capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.battle.perform_action(json.loads(result.stdout))
        self.assertEqual(self.battle.pending_damage_choice["unit_id"], self.rider.unit_id)
        self.assertEqual(len(self.battle.pending_damage_choice["options"]), 3)
