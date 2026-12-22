"""Public player hints, status readouts and versioned battle submissions."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.snake_king import SnakeCounterStatus
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError, battle_state_for_viewer


def duel(actor_code="excel_r285", enemy_code="excel_r120"):
    battle = Battle(width=10, height=10)
    actor = create_hero(actor_code, 1)
    enemy = create_hero(enemy_code, 2)
    battle.add_unit(actor, Position(2, 3))
    battle.add_unit(enemy, Position(3, 3))
    battle.configure_turn_order([actor.unit_id, enemy.unit_id])
    battle.start_battle()
    return battle, actor, enemy


class BattleGuidanceTests(unittest.TestCase):
    def check_client(self, payload, code):
        if not shutil.which("node"):
            self.skipTest("requires Node.js")
        script = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {attackGuide, attackMissReason, withinAttackGuide} from './static/tactical/attack-guide.js';
import {withStatusChanges} from './static/tactical/status-changes.js';
import {battleWaitPhase} from './static/tactical/turn-bar.js';
import {state} from './static/core/state.js';
const data = JSON.parse(readFileSync(0,'utf8'));
""" + code
        result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                                input=json.dumps(payload), capture_output=True, text=True,
                                encoding="utf-8", timeout=12)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_range_reason_uses_real_legality_and_keeps_empty_positions_out_of_targets(self):
        battle, actor, enemy = duel()
        for point, reason in [(Position(8, 3), "超出射程"), (Position(4, 4), "直线")]:
            enemy.position = point
            original = battle.action_snapshot_for(actor)
            self.assertNotIn("attack_guide", json.dumps(original))
            view = battle_state_for_viewer(battle, 1)
            action = next(a for a in view["active_units"][0]["actions"]["actions"] if a["code"] == "attack")
            self.assertEqual(original, battle.action_snapshot_for(actor))
            self.assertNotIn(enemy.unit_id, action["preview"]["target_unit_ids"])
            self.assertEqual(action["preview"]["cells"], [])
            restricted = battle.basic_attack_preview_for_payload(actor, player_visible_ids={actor.unit_id})
            self.assertNotIn(enemy.unit_id, restricted["attack_guide"]["rejected"])
            self.check_client([action, point.to_dict(), enemy.unit_id, actor.unit_id, reason], """
const [action, p, enemy, actor, reason] = data;
const guide = attackGuide(action);
assert(withinAttackGuide(guide, 3, 3));
assert(!withinAttackGuide(guide, p.x, p.y));
assert(attackMissReason(action, p.x, p.y, {id:enemy}).includes(reason));
assert.match(attackMissReason(action, 3, 3, null), /空格/);
assert.match(attackMissReason(action, 2, 3, {id:actor}), /自己/);
assert.equal(attackGuide({...action,preview:{...action.preview,cell_targeted_attack:true}}),null);
""")

    def test_snake_mark_reopens_spent_attack_and_displays_its_source_once(self):
        battle, actor, enemy = duel()
        enemy.add_status(SnakeCounterStatus(), source=actor)
        actor.attacks_used = actor.attack_actions_per_turn()
        before = battle_state_for_viewer(battle, 1)
        battle.perform_action({"type": "skill", "skill_code": "venom_spray", "unit_id": actor.unit_id,
                               "cells": [{"x": x, "y": y} for x in [3, 4] for y in [3, 4]]})
        while battle.pending_chain:
            battle.perform_action({"type": "chain_skip"})
        after = battle_state_for_viewer(battle, 1)
        self.assertEqual(before["active_units"][0]["actions"]["attacks_left"], 0)
        self.assertEqual(after["active_units"][0]["actions"]["attacks_left"], 1)
        self.assertNotIn("attack_sources", battle.action_snapshot_for(actor))
        self.check_client([before, after, enemy.unit_id, actor.unit_id], r"""
const [before, after, enemy, actor] = data;
const loss = {actorId:enemy,mana:1,delay:230};
const cues = withStatusChanges([loss],before,after);
assert.equal(cues.length,2);
assert.equal(cues.find(c=>c.actorId===enemy).changes[0],'毒蛇 1 → 2');
assert.equal(cues.find(c=>c.actorId===enemy).delay,230);
assert.match(cues.find(c=>c.actorId===actor).changes[0],/普攻次数 \+1 · 毒蛇点数连击/);
assert.deepEqual(withStatusChanges([],after,after),[]);
assert.deepEqual(withStatusChanges([],after,{...after,units:[]}),[]);
""")

    def test_repeated_version_does_not_end_a_later_turn(self):
        room = GameRoom("QA5791", mode="bp")
        _, token = room.create_host("甲方", account_user_id=1)
        _, opponent = room.join("乙方", account_user_id=2)
        room.battle, actor, _ = duel("excel_r063", "excel_r062")
        room.status = "battle"
        original = room.battle_input_version()
        payload = {"type": "end_turn", "_input_version": original}
        room.perform_action(token, payload)
        self.assertNotEqual(original, room.battle_input_version())
        room.perform_action(opponent, {"type": "end_turn"})
        self.assertEqual(room.battle.current_turn_unit(), actor)
        revision = room.battle_input_version()
        with self.assertRaisesRegex(RoomError, "战局已更新"):
            room.perform_action(token, payload)
        self.assertEqual(room.battle_input_version(), revision)
        self.assertEqual(room.battle.current_turn_unit(), actor)

    def test_offline_releases_the_long_ai_read_without_replaying_a_command(self):
        self.check_client({}, """
const {fetchJson} = await import('./static/core/net.js');
const events = new EventTarget();
globalThis.addEventListener = events.addEventListener.bind(events);
globalThis.removeEventListener = events.removeEventListener.bind(events);
let requests = 0;
globalThis.fetch = (url, {signal,method}) => new Promise((resolve,reject) => {
  requests++;
  assert.equal(method, undefined);
  signal.addEventListener("abort", () => reject(signal.reason));
});
state.room = {room_id:"AI23"};
const poll = fetchJson("/api/rooms/state", {timeoutMs:30000,abortOnOffline:true});
events.dispatchEvent(new Event("offline"));
await assert.rejects(poll, error => error.transport === true);
assert.equal(requests,1);
assert(!state.reconcilingAction);
assert(!state.battleRetry);
""")

    def test_ai_move_keeps_each_preview_frame_until_due_and_commits_only_once(self):
        room = GameRoom("QA5792", mode="bp")
        room.create_host("甲方", account_user_id=1)
        room.join("乙方", account_user_id=2)
        room.battle, actor, target = duel("excel_r063", "excel_r062")
        room.status = "battle"
        actor.owner_seat_id, target.owner_seat_id = 1, 2
        room.seats[1].ai_takeover = True
        viewer = room.seats[2]
        path = [{"x": 2, "y": 4}, {"x": 2, "y": 5}]
        move = {"type": "move", "unit_id": actor.unit_id, "path": path, "x": 2, "y": 5}
        revision = room.battle_input_version()
        with mock.patch("wujiang.tactical.rooms.multiplayer.time.time", return_value=100) as clock, \
                mock.patch.object(room, "_next_ai_planned_action", side_effect=[(move, "ai_turn", actor), None]) as plan, \
                mock.patch.object(room, "_perform_battle_action", wraps=room._perform_battle_action) as perform:
            room._advance_simulation_due()
            for phase, count, ms in [("announce", 0, 250), ("selecting", 1, 180), ("confirm", 2, 700)]:
                frame = room._visible_pending_action_for_viewer(viewer)
                self.assertEqual((frame["phase"], frame["visible_count"], frame["next_frame_ms"]), (phase, count, ms))
                self.assertNotIn("payload", frame)
                self.assertNotIn("next_due_at", frame)
                self.assertEqual(room.battle_input_version(), revision)
                self.assertEqual(actor.position, Position(2, 3))
                due = room.pending_simulation_action["next_due_at"]
                clock.return_value = due - 0.001
                self.assertEqual(room._advance_simulation_due(), 0)
                self.assertEqual(room._advance_simulation_due(), 0)
                perform.assert_not_called()
                plan.assert_called_once()
                # A late poll still reveals the next frame, never a burst of moves.
                clock.return_value = due + 3
                room._advance_simulation_due()
            perform.assert_called_once_with(move, reason="ai_turn")
            self.assertEqual(actor.position, Position(2, 5))
            self.assertNotEqual(room.battle_input_version(), revision)
            self.assertIsNone(room.pending_simulation_action)

    def test_ai_timing_preserves_target_reading_and_all_ai_playback(self):
        room = GameRoom("QA5793", mode="bp")
        room.create_host("甲方", account_user_id=1)
        room.join("乙方", account_user_id=2)
        room.battle, actor, target = duel()
        actor.owner_seat_id, target.owner_seat_id = 1, 2
        room.seats[1].ai_takeover = True
        cells = [{"x": 3, "y": 3}, {"x": 3, "y": 2}]
        with mock.patch("wujiang.tactical.rooms.multiplayer.time.time", return_value=10):
            def lead(kind, **kwargs):
                payload = {"type": kind, **kwargs}
                meta = room._build_pending_action_meta(payload, reason="ai_turn", actor=actor)
                self.assertEqual(meta["payload"], payload)
                return round(meta["next_due_at"] - 10, 3)

            self.assertEqual(lead("chain_skip"), 0.42)
            self.assertEqual(lead("end_turn"), 0.55)
            self.assertEqual(lead("attack", cells=cells), 0.25)
            self.assertEqual(lead("skill", cells=cells), 0.55)
            self.assertEqual(lead("attack", target_unit_id=target.unit_id), 1.3)
            self.assertEqual(lead("skill", cells=[{}]), 1.3)
            room.seats[2].ai_takeover = True
            self.assertEqual(lead("attack", cells=cells), 1.3)
            room.simulation_speed = 2
            self.assertEqual(lead("chain_skip"), 0.65)

    def test_ai_preview_uses_only_public_target_bodies_and_preserves_path_steps(self):
        self.check_client({}, """
const {syncAiPreview} = await import('./static/tactical/battle-ui.js');
const body = [{x:1,y:2},{x:1,y:3}];
const view = {units:[{id:'target',position:body[0],occupied_cells:body}]};
const meta = {actor_is_ai:true, action_type:'attack', target_unit_ids:['target','absent'], visible_count:0};
state.room = {simulation:{pending_action:meta}};
syncAiPreview(null,view);
assert.deepEqual(state.aiPreview.cells,body);
assert.equal(state.aiPreview.visibleCount,2);
meta.target_unit_ids = [];
syncAiPreview(null,view);
assert.equal(state.aiPreview.visibleCount,0);
meta.target_unit_ids = ['target'];
meta.cells = body;
syncAiPreview(null,view);
assert.equal(state.aiPreview.visibleCount,0);
meta.visible_count = 2;
syncAiPreview(null,view);
assert.equal(state.aiPreview.visibleCount,2);
meta.action_type = 'move';
meta.path = [{x:3,y:3},{x:3,y:4}];
meta.visible_count = 1;
syncAiPreview(null,view);
assert.deepEqual(state.aiPreview.cells,meta.path);
assert.equal(state.aiPreview.visibleCount,1);
state.replayMode = true;
syncAiPreview(null,view);
assert.equal(state.aiPreview,null);
""")

    def test_ai_wait_uses_public_step_progress_and_respects_human_response(self):
        self.check_client({}, """
const room = {active_seat_id:2,seats:[{player_id:2,is_ai:true},{player_id:1}],simulation:{}};
assert.equal(battleWaitPhase(room,{},{}),'AI 思考');
room.simulation.pending_action={actor_is_ai:true,action_type:'move',path:[{}, {}, {}],visible_count:2};
assert.equal(battleWaitPhase(room,{},{}),'移动 2/3');
room.simulation.pending_action.phase='confirm';
room.simulation.pending_action.visible_count=3;
assert.equal(battleWaitPhase(room,{},{}),'移动 3/3');
assert.equal(battleWaitPhase({simulation:{pending_action:{actor_is_ai:true,action_type:'attack',phase:'confirm'}}},{},{}),'AI 普攻');
room.simulation.pending_action.phase='announce';
room.simulation.pending_action.path=[];
assert.equal(battleWaitPhase(room,{},{}),'AI 移动');
room.simulation.pending_action=null;
room.active_seat_id=1;
assert.equal(battleWaitPhase(room,{pending_chain:{}},{control:'AI'}),'');
room.viewer_player_id=3;
room.viewer_team_id=1;
room.seats[1].team_id=1;
assert.equal(battleWaitPhase(room,{pending_chain:{}},{control:'AI'}),'等玩家响应');
assert.equal(battleWaitPhase(room,{},{}),'等待队友');
room.seats[1].team_id=2;
assert.equal(battleWaitPhase(room,{},{}),'等待对手');
state.battleSubmitting=true;
state.battleSubmission='提交响应';
assert.equal(battleWaitPhase(room,{pending_chain:{}},{}),'提交响应');
state.connectionLostAt=10;
assert.equal(battleWaitPhase(room,{pending_chain:{}},{}),'重连中');
""")
