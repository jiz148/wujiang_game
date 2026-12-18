"""Structural checks on the frontend module graph.

The rest of the frontend suite asserts against source text, which cannot catch a
broken import. These tests load the real module graph so that a missing export
or a cross-domain dependency fails here instead of in the browser.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"
VERIFIER = ROOT / "tools" / "verify_frontend_modules.mjs"

sys.path.insert(0, str(ROOT / "tools"))
from verify_frontend_globals import scan as scan_undefined_identifiers  # noqa: E402

NODE = shutil.which("node")

# Neither game domain may reach into the other; anything they genuinely share
# belongs in core/ or is mediated by the backend.
FORBIDDEN_EDGES = [("tactical", "strategic"), ("strategic", "tactical")]


class FrontendModuleGraphTests(unittest.TestCase):
    @unittest.skipIf(NODE is None, "node is required to evaluate stat allocation")
    def test_stat_allocations_hide_the_wheel_and_keep_other_prompts(self) -> None:
        script = """
import assert from 'node:assert/strict';
import { state } from './static/core/state.js';
import { displayActions } from './static/tactical/vfx.js';
import { allocationBalance, promptAllocation, validAllocation } from './static/tactical/stat-allocation.js';
const spec = {order: ['attack', 'defense', 'attack_range'], total: 12,
  minimums: {attack:1, defense:1, attack_range:1}, maximums: {attack:7, defense:7, attack_range:7},
  values: [4,4,4], choice_mode: 'choice_code', locked: 0};
const codes = ['4,4,4', '7,4,1'];
const prompt = {kind:'required_option_selection', prompt_id:'p', unit_id:'u',
  options: codes, choice_context: {allocation: spec}};
state.battle = {pending_damage_choice: prompt};
assert.equal(promptAllocation(prompt), spec);
assert.deepEqual(displayActions(), []);
assert.equal(allocationBalance(spec, [4,4,3]), 1);
assert.equal(allocationBalance(spec, [4,4,5]), -1);
assert.equal(validAllocation(spec, [5,4,3], codes), false);
assert.equal(validAllocation(spec, [7,4,1], codes), true);
const five = {order:['attack','defense','speed','attack_range','mana'], total:10,
  minimums:{attack:1, defense:1, speed:1, attack_range:1, mana:0},
  maximums:{attack:7, defense:7, speed:7, attack_range:7, mana:6},
  values:[2,3,2,2,1], choice_mode:'sequential_numbers', locked:1};
assert.equal(validAllocation(five, [2,4,2,2,0], []), true);
assert.equal(validAllocation(five, [3,3,2,2,0], []), false);
assert.equal(validAllocation(five, [2,4,2,1,0], []), false);
prompt.choice_context = {option_labels:{keep:'保持当前配置'}};
prompt.options = ['keep'];
assert.equal(displayActions()[0].target_unit_id, 'keep');
"""
        result = subprocess.run(
            [NODE, "--input-type=module", "-e", script], cwd=ROOT,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, msg=f"{result.stdout}\n{result.stderr}")

    @unittest.skipIf(NODE is None, "node is required to evaluate board movement")
    def test_move_path_uses_legal_boarding_cells_for_selection_and_confirmation(self) -> None:
        script = """
import assert from 'node:assert/strict';
import { state } from './static/core/state.js';
import { currentPreview, movePathAnchorForClickedCell, setStagedMovePath,
         canCompleteTargetSelection } from './static/tactical/targeting.js';
const knight = {id: 'rider', player_id: 1, position: {x: 2, y: 2}, mounted_on_unit_id: 'steel'};
const steel = {id: 'steel', player_id: 1, position: knight.position, is_mount: true,
  ridden_by_unit_id: knight.id, occupied_cells: [knight.position, {x: 2, y: 3}]};
const horse = {id: 'horse', player_id: 1, position: {x: 3, y: 2}, is_mount: true};
const enemy = {id: 'enemy', player_id: 2, position: {x: 3, y: 3}, is_mount: true};
const move = {kind: 'move', code: 'move', available: true, preview: {
  cells: [horse.position], selection: {mode: 'move_path', max_steps: 2}}};
state.screen = 'battle';
state.room = {viewer_player_id: 1};
state.battle = {board: {width: 7, height: 7}, units: [knight, steel, horse, enemy],
  active_units: [{unit_id: knight.id, actions: {actions: [move]}}]};
state.selectedUnitId = knight.id;
state.selectedActionCode = move.code;
assert.equal(currentPreview().cellKeys.has('3,2'), true);
assert.deepEqual(movePathAnchorForClickedCell(move, horse.position), horse.position);
assert.equal(movePathAnchorForClickedCell(move, enemy.position), null);
setStagedMovePath([horse.position]);
assert.equal(canCompleteTargetSelection(), true);
// Another rider took the horse before confirmation.
move.preview.cells = [];
horse.ridden_by_unit_id = 'ally';
assert.equal(canCompleteTargetSelection(), false);
setStagedMovePath([]);
assert.equal(movePathAnchorForClickedCell(move, horse.position), null);
// Passing over an enemy still does not authorize landing on it.
knight.ignore_units_while_moving = true;
assert.deepEqual(movePathAnchorForClickedCell(move, enemy.position), enemy.position);
setStagedMovePath([enemy.position]);
assert.equal(canCompleteTargetSelection(), false);
"""
        result = subprocess.run(
            [NODE, "--input-type=module", "-e", script], cwd=ROOT,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, msg=f"{result.stdout}\n{result.stderr}")

    @unittest.skipIf(NODE is None, "node is required to evaluate the placement prompt")
    def test_board_placements_keep_original_options_and_only_offer_valid_exits(self) -> None:
        script = """
import { displayActions } from './static/tactical/vfx.js';
import { boardChoice } from './static/tactical/board-choices.js';
import { unitOccupiedCells } from './static/core/net.js';
import { state } from './static/core/state.js';
import assert from 'node:assert/strict';
const actor = { id: 'actor', position: {x: 1, y: 2}, occupied_cells: [{x: 1, y: 2}] };
state.battle = { units: [actor, { id: 'ally', name: '友军' }],
  pending_damage_choice: { kind: 'optional_placement', unit_id: 'actor',
    action_name: '选择落点', options: ['2,3', 'ally@4,5'] } };
const prompt = state.battle.pending_damage_choice;
let placement = boardChoice(prompt);
assert.deepEqual(displayActions(), []);
assert.equal(placement.cells.get('2,3')[0].value, '2,3');
assert.equal(placement.cells.get('4,5')[0].value, 'ally@4,5');
assert.equal(placement.cells.get('4,5')[0].unitId, 'ally');
for (const kind of ['optional_placement', 'electronic_teleport', 'end_dash']) {
  assert.deepEqual(boardChoice({...prompt, kind}).buttons.map(b => b.value), ['decline']);
}
prompt.kind = 'formation';
prompt.options = ['ally@4,5', 'actor@4,5'];
placement = boardChoice(prompt);
assert.deepEqual(placement.cells.get('4,5').map(o => o.value), prompt.options);
assert.deepEqual(placement.buttons, []);
prompt.kind = 'required_placement';
prompt.action_name = 'DRDUSH第2/3步';
prompt.options = ['1,2', '3,2'];
prompt.choice_context = {step_origin: {x: 2,y: 2}, route_cells: [{x: 2,y: 2}]};
placement = boardChoice(prompt);
assert.deepEqual(displayActions(), []);
assert.deepEqual([...placement.cells.keys()], ['1,2', '3,2']);
assert.deepEqual(placement.buttons, []);
assert.deepEqual(unitOccupiedCells(actor), [{x: 2, y: 2}]);
assert.deepEqual(actor.occupied_cells, [{x: 1, y: 2}]);
prompt.kind = 'required_option_selection';
prompt.options = ['0,1', '1,0'];
prompt.choice_context = {};
assert.equal(boardChoice(prompt), null);
assert.equal(displayActions().length, 2);
prompt.options.push('finish');
prompt.choice_context = {board_cells: true, option_labels: {finish: '完成身体'}};
assert.deepEqual(boardChoice(prompt).buttons, [{name: '完成身体', value: 'finish'}]);
assert.deepEqual(unitOccupiedCells(actor), [{x: 1, y: 2}]);
"""
        result = subprocess.run(
            [NODE, "--input-type=module", "-e", script], cwd=ROOT,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, msg=f"{result.stdout}\n{result.stderr}")

    @unittest.skipIf(NODE is None, "node is required to link-check the frontend modules")
    def test_module_graph_links_and_evaluates(self) -> None:
        result = subprocess.run(
            [NODE, str(VERIFIER)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, msg=f"{result.stdout}\n{result.stderr}")
        self.assertIn("LINK OK", result.stdout)

    def test_tactical_and_strategic_modules_do_not_import_each_other(self) -> None:
        violations: list[str] = []
        for domain, forbidden in FORBIDDEN_EDGES:
            for module in sorted((STATIC / domain).glob("*.js")):
                source = module.read_text(encoding="utf-8")
                for specifier in re.findall(r"^import .*? from '([^']+)';", source, re.M):
                    if f"/{forbidden}/" in specifier or specifier.startswith(f"./{forbidden}/"):
                        violations.append(f"{domain}/{module.name} imports {specifier}")
        self.assertEqual(violations, [], msg="the two game domains must stay independent")

    def test_every_shipped_module_is_reachable_from_the_entry_point(self) -> None:
        reachable: set[Path] = set()

        def walk(module: Path) -> None:
            module = module.resolve()
            if module in reachable or not module.exists():
                return
            reachable.add(module)
            source = module.read_text(encoding="utf-8")
            for specifier in re.findall(r"^import .*? from '([^']+)';", source, re.M):
                walk(module.parent / specifier)

        walk(STATIC / "app.js")
        # Classic scripts loaded directly by index.html are not part of the graph.
        classic = {"home-ui.js", "replay-ui.js", "battle-feedback.js", "analytics.js"}
        shipped = {
            path.resolve()
            for path in STATIC.rglob("*.js")
            if path.name not in classic
        }
        self.assertEqual(shipped - reachable, set(), msg="dead frontend module found")

    def test_no_module_reads_an_identifier_it_never_imports(self) -> None:
        """Catch the failure the link check structurally cannot see.

        A name that was module-local before the split has no import to resolve,
        so the graph links cleanly and the browser only throws once it executes
        that line. Splitting `app.js` left 13 modules calling `$` this way.
        """
        findings = scan_undefined_identifiers()
        detail = "; ".join(f"{module}: {', '.join(sorted(names))}" for module, names in findings.items())
        self.assertEqual(findings, {}, msg=f"undefined identifiers would throw at runtime -> {detail}")


if __name__ == "__main__":
    unittest.main()
