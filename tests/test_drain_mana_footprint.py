"""Player and AI targeting of a single unit whose four cells have separated."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class DrainManaFootprintTests(unittest.TestCase):
    @staticmethod
    def situation(code="excel_r187", x=4):
        battle = Battle(width=12, height=12)
        caster, hupa = create_hero(code, 1), create_hero("excel_r274", 2)
        hupa.set_footprint_offsets([(0, 0), (5, 1), (2, 4), (-1, 8)])
        battle.add_unit(caster, Position(x, 5))
        battle.add_unit(hupa, Position(3, 1))
        battle.configure_turn_order([caster.unit_id, hupa.unit_id])
        battle.start_battle()
        caster.current_mana, hupa.current_mana, hupa.mana_points = 3, 4, 0
        drain = next(skill for skill in caster.skills if "吸魔" in skill.name)
        return battle, caster, hupa, battle.skill_action_entry(caster, drain)

    def test_non_anchor_cell_is_one_target_for_each_ai(self):
        battle, caster, hupa, action = self.situation()
        self.assertEqual(action["preview"]["target_unit_ids"], [hupa.unit_id])
        self.assertCountEqual(action["preview"]["cells"], [c.to_dict() for c in battle.unit_cells(hupa)])
        standard = build_skill_candidates(battle, caster, action, difficulty_profile("standard"), instant_only=False)
        self.assertEqual(len(standard), 1)
        for payload in (standard[0].payload, simple_skill(battle, caster, action),
                        tendency_skill(battle, caster, action)):
            self.assertEqual(battle.build_queued_action(payload).target_unit_ids, [hupa.unit_id])

    def test_variants_keep_their_own_range_and_require_alignment(self):
        for code, reach in (("excel_r187", 1), ("excel_r035", 2), ("excel_r080", 3)):
            with self.subTest(code=code):
                battle, caster, hupa, action = self.situation(code, x=5 - reach)
                self.assertEqual(action["preview"]["target_unit_ids"], [hupa.unit_id])
                caster.position = Position(4 - reach, 5)
                skill = caster.get_skill(action["code"])
                self.assertEqual(battle.skill_action_entry(caster, skill)["preview"]["target_unit_ids"], [])
                with self.assertRaises(ActionError):
                    battle.build_queued_action(dict(type="skill", unit_id=caster.unit_id,
                                                    skill_code=skill.code, target_unit_id=hupa.unit_id))
                if reach > 1:
                    caster.position = Position(3, 6)
                    self.assertEqual(battle.skill_action_entry(caster, skill)["preview"]["target_unit_ids"], [])

    @unittest.skipUnless(shutil.which("node"), "Requires Node.js for player input")
    def test_click_adjacent_cell_drains_shared_mana_once(self):
        battle, caster, hupa, action = self.situation()
        view = {"input_player": 1, "board": {"width": 12, "height": 12},
                "units": [unit.to_public_dict(battle) for unit in (caster, hupa)],
                "active_units": [{"unit_id": caster.unit_id, "actions": {"actions": [action]}}]}
        script = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
registerHooks({resolve(specifier, context, next) {
  const result = next(specifier, context);
  if (!context.parentURL?.endsWith('/board-input.js') || !result.url.endsWith('/room-api.js')) return result;
  const stub = 'export * from ' + JSON.stringify(result.url) +
    '; export function performAction(payload) { globalThis.sent = payload; }';
  return {url:'data:text/javascript,' + encodeURIComponent(stub), shortCircuit:true};
}});
const {onBoardClick} = await import('./static/tactical/board-input.js');
const {state} = await import('./static/core/state.js');
const {activeOccupantAt, sharedBodyCell} = await import('./static/core/net.js');
const battle = JSON.parse(readFileSync(0, 'utf8'));
const [caster, hupa] = battle.units;
Object.assign(state, {screen:'battle', room:{viewer_player_id:1}, battle,
                      selectedUnitId:caster.id, selectedActionCode:'drain_mana'});
const face = sharedBodyCell(hupa);
assert.deepEqual(face, {x:5, y:5});
onBoardClick(face.x, face.y, activeOccupantAt(face.x, face.y));
assert.equal(globalThis.sent.target_unit_id, hupa.id);
process.stdout.write(JSON.stringify(globalThis.sent));
"""
        result = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(view),
                                cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                text=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual((payload["x"], payload["y"]), (5, 5))
        battle.perform_action(payload)
        for _ in range(8):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((caster.current_mana, hupa.current_mana, hupa.mana_points), (4, 3, 0))
