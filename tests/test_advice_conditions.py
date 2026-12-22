"""Check tactical line selection with the actions exposed to a human player."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.excel_roster import SkySanctuarySkill
from wujiang.tactical.heroes.mind_demon import MindSuppressionStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def snapshot(number, *, hp=1, mana=None, points=0, ally=None, enemy=None, mark=False,
             adjacent=False, shield=False, sanctuary=False, injured_before_turn=False, defense=None):
    game = Battle(width=12, height=12)
    actor = create_hero(f"excel_r{number}", 1)
    foe = create_hero("ellie", 2)
    game.add_unit(actor, Position(3, 3))
    game.add_unit(foe, Position(4 if adjacent else 5, 3))
    turn_order = [actor, foe]
    for player, position in [(1, ally), (2, enemy)]:
        if position:
            unit = create_hero("dark_human", player)
            game.add_unit(unit, Position(*position))
            turn_order.append(unit)
    game.configure_turn_order([u.unit_id for u in turn_order])
    if injured_before_turn:
        actor.current_hp = hp
    game.start_battle()
    actor.current_hp = hp
    actor.mana_points = points
    if defense is not None:
        actor.base_stats.defense = defense
    if mana is not None:
        actor.current_mana = mana
    if ally:
        turn_order[2].current_hp = 0.5
    if shield:
        foe.add_temporary_shields(1)
    if sanctuary:
        SkySanctuarySkill().execute(game, actor, {})
    if mark:
        foe.add_status(MindSuppressionStatus(game.turn_number), source=actor)
    return battle_state_for_viewer(game, 1)


@unittest.skipUnless(shutil.which("node"), "Node.js is required")
class AdviceConditionTests(unittest.TestCase):
    def test_relevance(self):
        states = [
            (snapshot(137, hp=.25), 2, 1),
            (snapshot(137, hp=.5), 1, 0),
            (snapshot(138, points=1), 1, None),
            (snapshot(138, points=2, mana=0), 0, 0),
            (snapshot(152), None, None),
            (snapshot(152, mark=True), 1, 1),
            (snapshot(181, adjacent=True, shield=True), 0, 0),
            (snapshot(181, adjacent=True), None, None),
            (snapshot(188, sanctuary=True), None, 0),
            (snapshot(188, enemy=(5, 4)), 1, None),
            (snapshot(188, enemy=(3, 6)), None, None),
            (snapshot(238, mana=0), 2, 2),
            (snapshot(239, mana=0), 2, 2),
            (snapshot(240, mana=0), 2, 2),
            (snapshot(257, adjacent=True), 2, None),
            (snapshot(257), None, None),
            (snapshot(269), 2, None),
            (snapshot(269, ally=(2, 3)), 1, None),
            (snapshot(289, hp=.25, adjacent=True, injured_before_turn=True), 0, 0),
            (snapshot(289, hp=.25, adjacent=True), None, 0),
            (snapshot(292, sanctuary=True), 2, 1),
            (snapshot(303, hp=.25), 2, 1),
            (snapshot(303, hp=.5), None, None),
            (snapshot(327, adjacent=True, shield=True), 2, None),
            (snapshot(334, hp=.25, ally=(2, 3)), 1, None),
            (snapshot(335, hp=.25, ally=(2, 3)), 2, None),
            (snapshot(336, hp=.25), None, None),
            (snapshot(351, ally=(8, 3)), 2, 0),
            (snapshot(351, ally=(9, 3)), None, 0),
            (snapshot(351, mana=1), 1, 0),
            (snapshot(357, defense=2), 0, None),
            (snapshot(357, defense=3), None, None),
        ]
        result = subprocess.run(
            ["node", "--input-type=module", "-e", r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {conditionSlot} from './static/tactical/advice/condition-slots.js';
for (const [battle, self, enemy] of JSON.parse(readFileSync(0, 'utf8'))) {
  const {units} = battle;
  const actor = units.find(u => u.id === battle.active_turn_unit_id);
  const opponent = units.find(u => u.player_id !== actor.player_id);
  const actions = battle.active_units.find(b => b.unit_id === actor.id).actions;
  const ctx = {battle, actor, subject:actor, enemy:false, actions, units};
  const before = JSON.stringify(battle);
  function check(actual, expected, side) {
    assert.equal(actual?.slot ?? null, expected, actor.hero_code + ' ' + side);
    if (actual) assert.ok(actual.priority >= 70 && actual.priority <= 89);
  }
  check(conditionSlot(ctx), self, 'self');
  check(conditionSlot({...ctx, actor:opponent, enemy:true, actions:null}), enemy, 'enemy');
  assert.equal(JSON.stringify(battle), before);
  if (['excel_r137', 'excel_r138', 'excel_r152', 'excel_r188', 'excel_r351'].includes(actor.hero_code)) {
    actor.cannot_use_skills = true;
    check(conditionSlot(ctx), null, 'skills disabled');
  }
}
"""], input=json.dumps(states), cwd=ROOT, text=True, encoding="utf-8", capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
