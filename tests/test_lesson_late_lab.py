"""Check the teaching examples against live lessons and the turns beyond them."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

if __package__:
    from . import test_tutorial_lessons as tutorial
else:
    import test_tutorial_lessons as tutorial

from wujiang.tactical.engine.core import Position, SummaryDamageRule


def scene(key, steps=0):
    lesson = tutorial.TutorialLessonTests()
    lesson.start(key)
    for _ in range(steps):
        lesson.play_step()
    return lesson, lesson.room.battle


class LateLessonExamples(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is required for client examples")
    def test_client_examples_throughout_lessons(self):
        frames = []
        for key in ("revive", "counters", "borrow", "control", "weather", "equip", "final_round"):
            game, _ = scene(key)
            for _ in range(6):
                snapshot = game.room.serialize_state(game.token)
                frames.append([key, snapshot["battle"]])
                if snapshot["room"]["tutorial"]["completed_at"]:
                    break
                game.play_step()
            else:
                self.fail(key)
        game, _ = scene("borrow", 1)
        game.play_step(target_unit_id="1")
        frames.append(["borrow", game.room.serialize_state(game.token)["battle"]])
        script = """
            import assert from 'node:assert/strict';
            import {lateExample} from './static/tactical/lesson-late-lab.js';
            for (const [key, battle] of frames) {
                const before = JSON.stringify(battle);
                const {title, pages} = lateExample(key, battle);
                assert.equal(JSON.stringify(battle), before);
                assert.ok(title && pages.length && pages.some(p => p.choice), key);
                assert.doesNotMatch(JSON.stringify(pages), /undefined|NaN|学员|超级信鸽|上杉|地狱再临|攻一魔免|可格挡反击/);
                if (key === "borrow") {
                    const comparison = pages[0].lines.map(text=>text.replaceAll("**",""));
                    const donor = battle.units.find(u=>u.player_id===2);
                    const sources = donor.raw_trait_text.split("；");
                    for (const [i,source] of sources.entries()) {
                        assert.ok(comparison.some(text=>text.includes("火葬者的特性"+(i+1)) && text.includes(source)));
                    }
                }
                for (const {title, lines, board, choice} of pages) {
                    assert.ok(title && lines.length && lines.every(Boolean), key);
                    if (board) {
                        const seen = new Set();
                        for (const {x,y,label} of board.cells) {
                            assert.ok(x >= 0 && x < board.width && y >= 0 && y < board.height && label);
                            seen.add(y*board.width+x);
                        }
                        assert.equal(seen.size,board.cells.length);
                    }
                    if (choice) {
                        assert.equal(choice.options.filter(o => o.correct).length,1);
                        assert.ok(choice.options.every(o => o.text && o.feedback));
                    }
                }
            }
            assert.match(JSON.stringify(lateExample(...frames.at(-1))), /借到了.*火葬者的特性2/);
        """
        result = subprocess.run(
            ["node", "--input-type=module", "-"], cwd=Path(__file__).resolve().parents[1],
            input="const frames = " + json.dumps(frames) + ";\n" + script,
            encoding="utf-8", capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1600:])

    def test_revival_trigger_space_and_destination(self):
        _, battle = scene("revive")
        attacker, silver, _ = battle.all_units()
        battle.perform_action(dict(type="attack", unit_id=attacker.unit_id, target_unit_id=silver.unit_id))
        for _ in range(3):
            if battle.pending_chain:
                battle.perform_action(dict(type="chain_skip"))
        self.assertFalse(silver.alive)
        self.assertNotIn(silver.unit_id, battle.hell_rebirth_unit_ids)

        lesson, battle = scene("revive", 1)
        silver = battle.destroyed_units[0]
        self.assertIn(silver.unit_id, battle.hell_rebirth_unit_ids)
        for x in (5, 7):
            self.assertIn(Position(x, 4), battle.hell_rebirth_options_for(silver))
        with patch.object(battle, "hell_rebirth_options_for", return_value=[]):
            battle.advance_hell_rebirths(1)
        self.assertFalse(battle.pending_respawn_unit_ids)
        lesson.play_step()
        self.assertEqual((1, 0, Position(5, 4)), (silver.current_hp, silver.current_mana, silver.position))

    def test_distinct_resources_and_damage(self):
        lesson, battle = scene("counters", 1)
        red, warrior = battle.all_units()
        self.assertEqual((4, 5), (red.current_mana, red.mana_points))
        lesson.play_step()
        self.assertEqual((3, 0), (red.current_mana, red.mana_points))
        self.assertFalse(warrior.alive)
        self.assertEqual(1, SummaryDamageRule().calculate_damage(5, 3))
        self.assertEqual(.5, SummaryDamageRule().calculate_damage(5, 5))

    def test_borrowed_immunity_checks_holder_then_expires(self):
        _, battle = scene("borrow", 2)
        hero, donor = battle.all_units()
        self.assertIn("攻一魔免", [t.name for t in donor.traits])
        for attack in (0, 1, 3):
            with patch.object(hero, "stat", return_value=attack):
                def blocked(skill=True, **kwargs):
                    return battle.validate_target(donor, hero, action_name="试算", is_skill=skill,
                                                  is_hostile=True, **kwargs).cancelled
                self.assertEqual(attack <= 1, blocked())
                self.assertFalse(blocked(False))
                self.assertFalse(blocked(ignore_magic_immunity=True))
                self.assertFalse(blocked(from_field_effect=True))
        for remaining in (2, 1, 1):
            self.assertEqual(remaining, hero.get_status("天眼借特性").duration)
            battle.end_turn()
        self.assertIsNone(hero.get_status("天眼借特性"))

    def test_control_range_and_turns(self):
        _, battle = scene("control", 2)
        _, warrior, snow = battle.all_units()
        control = warrior.get_status("操纵")
        self.assertTrue(control.normal_move_destination_allowed(battle, warrior, Position(7, 4)))
        self.assertFalse(control.normal_move_destination_allowed(battle, warrior, Position(8, 4)))
        warrior.position = Position(7, 4)
        self.assertFalse(battle.attack_target_allowed(warrior, snow)[0])
        self.assertTrue(warrior.get_skill("harden").can_use(battle, warrior)[0])
        for remaining in (3, 2, 2, 2, 1, 1, 1):
            self.assertEqual(1, warrior.player_id)
            self.assertEqual(remaining, warrior.get_status("操纵").duration)
            battle.end_turn()
        self.assertIsNone(warrior.get_status("操纵"))
        self.assertEqual(2, warrior.player_id)

        _, battle = scene("control", 2)
        caster, warrior, _ = battle.all_units()
        caster.alive = False
        caster.current_hp = 0
        battle.cleanup_dead_units()
        self.assertIsNone(battle.winner)
        self.assertEqual(1, warrior.player_id)
        control = warrior.get_status("操纵")
        self.assertEqual(Position(3, 4), control.center(battle))
        warrior.position = Position(8, 3)
        self.assertFalse(warrior.get_skill("harden").can_use(battle, warrior)[0])
        self.assertTrue(control.normal_move_destination_allowed(battle, warrior, Position(7, 3)))

    def test_avalanche_counts_both_players_turns(self):
        _, battle = scene("weather", 2)
        snow, fire = battle.all_units()
        self.assertEqual(5, snow.stat("speed"))
        for remaining in (5, 4, 3, 2, 1):
            self.assertEqual(remaining, battle.field_effects[0].duration)
            if remaining == 4:
                actions = {a["code"]: a["available"] for a in battle.action_snapshot_for(fire)["actions"]}
                self.assertTrue(actions["attack"])
                self.assertFalse(actions["move"])
                self.assertFalse(actions["shensu"])
            battle.end_turn()
        self.assertFalse(battle.field_effects)
        self.assertEqual(3, snow.stat("speed"))
        self.assertTrue(fire.get_skill("shensu").can_use(battle, fire)[0])

    def test_sword_equipment_healing_and_unequip(self):
        lesson, battle = scene("equip", 3)
        crafter, _, host, sword = battle.all_units()
        self.assertIs(crafter, battle.current_turn_unit())
        targets = sword.get_skill("sword_equip").preview(battle, sword)["target_unit_ids"]
        self.assertCountEqual((crafter.unit_id, host.unit_id), targets)
        lesson.play_step()
        self.assertIsNone(sword.position)
        self.assertEqual(4, host.stat("defense"))
        host.current_hp = .5
        battle.end_turn()
        battle.end_turn()
        self.assertIs(host, battle.current_turn_unit())
        self.assertEqual(.75, host.current_hp)
        battle.perform_action(dict(type="skill", unit_id=host.unit_id,
                                   skill_code="sword_cancel:" + sword.unit_id, x=5, y=3))
        self.assertEqual(Position(5, 3), sword.position)
        self.assertEqual(2, host.stat("defense"))

    def test_round_limit_tie_summon_and_equipment(self):
        _, battle = scene("final_round")
        with patch("wujiang.tactical.engine.core.random.choice", return_value=2) as pick:
            battle._finish_at_round_limit()
        pick.assert_called_once_with((1, 2))
        self.assertEqual(2, battle.winner)
        _, battle = scene("final_round", 2)
        self.assertEqual(1, battle.winner)
        self.assertIn("红队 2、蓝队 1", battle.win_reason_text)
        _, battle = scene("equip", 4)
        battle._finish_at_round_limit()
        self.assertIn("红队 2、蓝队 1", battle.win_reason_text)
