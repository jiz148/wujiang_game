"""Action-wheel balances come from the acting unit's public counters."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class ActionResourcesTests(unittest.TestCase):
    def test_public_allowances(self):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", """
import assert from 'node:assert/strict';
import {actionAllowance as label} from './static/tactical/action-resources.js';

const actor = {normal_move_actions_per_turn:3, normal_move_actions_used:1, attacks_per_turn:3, attacks_used:1};
const move = {kind:'move',available:true,preview:{selection:{max_steps:4}}};
assert.equal(label(move, actor), '余 2 次');
assert.equal(label(move, {...actor, traits:[{name:'任意时机移动'}]}), '余 4 步');
assert.equal(label(move, {...actor, statuses:[{name:'固有结界'}]}), '余 4 步');
assert.equal(label(move, {...actor, normal_move_actions_per_turn:1}), '余 4 步');
assert.equal(label(move, {...actor, normal_move_actions_per_turn:1000000}), '余 4 步');
assert.equal(label(move, {}), '');
const hit = {kind:'attack',attack_use_cost:1};
assert.equal(label(hit, actor), '余 2 次');
assert.equal(label(hit, actor, 1), '余 1 次');
assert.equal(label({...hit, attack_use_cost:0}, actor, 1), '');
const skill = {kind:'skill', max_uses_per_turn:2, uses_this_turn:1};
assert.equal(label(skill), '余 1 次');
assert.equal(label({...skill, extra_turn_uses_available:true}), '');
assert.equal(label({...skill, preview:{selection:{mode:'choice_pattern', choices:[{code:'free'}]}}}), '');
assert.equal(label({kind:'skill', max_uses_per_turn:2}), '');
assert.equal(label({kind:'skill', preview:{free_uses_remaining:3}}), '');
assert.equal(label({kind:'skill', window_remaining_uses:3}), '余 3 次');
const ultimate = {...skill, max_uses_per_battle:1, uses_this_battle:1, additional_battle_uses:1};
assert.equal(label(ultimate), '本场余 1 次');
assert.equal(label({...ultimate, additional_battle_uses:2}), '余 1 次');
"""],
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            text=True, encoding="utf-8", timeout=8,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
