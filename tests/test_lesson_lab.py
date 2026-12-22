"""Check the illustrated examples against isolated continuations of real lessons."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

if __package__:
    from . import test_tutorial_lessons as lessons
else:
    import test_tutorial_lessons as lessons

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def perform(battle, **action):
    """Play past an optional reaction, stopping for mandatory choices."""
    battle.perform_action(action)
    for _ in range(20):
        if battle.pending_damage_choice or not battle.pending_chain:
            return
        battle.perform_action({"type": "chain_skip"})
    raise AssertionError("Reaction chain did not settle")


def advance(battle, turns=1):
    for _ in range(turns):
        perform(battle, type="end_turn")


def find(battle, code):
    return next(u for u in battle.all_units() if u.hero_code == code)


class LessonLabTests(unittest.TestCase):
    def start(self, name, steps=0):
        self.game = lessons.TutorialLessonTests()
        self.game.start(name)
        for _ in range(steps):
            self.game.play_step()
        return self.game.room.battle

    def snapshot(self):
        return self.game.room.serialize_state(self.game.token)

    def test_stealth_switches_viewer_on_second_board(self):
        battle = self.start("stealth", 1)
        own, enemy = (battle_state_for_viewer(battle, seat)["units"] for seat in (1, 2))
        self.assertEqual({u["name"] for u in own}, {"红衣", "魔战士"})
        self.assertEqual([u["name"] for u in enemy], ["魔战士"])
        red, warrior = battle.player_units(1)[0], battle.player_units(2)[0]
        perform(battle, type="move", unit_id=red.unit_id, x=4, y=4)
        self.assertTrue(red.is_stealthed())
        self.assertFalse(battle.unit_can_be_selected(red, actor=warrior)[0])
        # The exercise cuts directly to 式. Check the intervening reveal too.
        perform(battle, **lessons.next_action(self.snapshot()))
        visible = next(u for u in battle_state_for_viewer(battle, 2)["units"] if u["name"] == "红衣")
        self.assertEqual((visible["mana"], visible["mana_points"]), (2.5, 5))
        self.start("stealth", 2)
        target = next(u for u in self.snapshot()["battle"]["units"] if u["name"] == "红衣")
        self.assertTrue(target["stealth_revealed"])
        self.game.play_step()

    def test_immunity_two_drills_two_attacks_then_assault(self):
        battle = self.start("immunity", 1)
        hunter, angel = find(battle, "excel_r088"), find(battle, "excel_r113")
        self.assertEqual((hunter.current_hp, angel.current_hp), (1, 0.5))
        perform(battle, **lessons.next_action(self.snapshot()))
        self.assertLess(hunter.current_hp, 1)
        battle = self.start("immunity", 3)
        rat, warrior = battle.player_units(1)[0], battle.player_units(2)[0]

        def choose(kind, value):
            self.assertEqual(battle.pending_damage_choice["kind"], kind)
            perform(battle, type="damage_choice", unit_id=rat.unit_id, target_unit_id=value)

        for y in (3, 4):
            advance(battle)
            choose("required_placement", f"4,{y}")
            self.assertEqual(rat.position, Position(4, y))
            perform(battle, type="attack", unit_id=warrior.unit_id, target_unit_id=rat.unit_id)
            self.assertEqual(rat.current_hp, 1)
            self.assertTrue(rat.magic_immunity and rat.physical_immunity)
            advance(battle)
        choose("required_unit_selection", warrior.unit_id)
        self.assertFalse(rat.magic_immunity or rat.physical_immunity)
        choose("required_placement", "4,3")
        self.assertEqual((warrior.current_hp, rat.position), (0.5, Position(4, 3)))

    def test_grow_two_resources_and_two_steps(self):
        battle = self.start("grow")
        rock = find(battle, "excel_r045")
        self.assertIsNotNone(battle.pending_chain)
        self.assertEqual((rock.current_mana, rock.mana_points), (4, 2))
        self.game.play_step()
        self.assertEqual((rock.current_mana, rock.mana_points), (3, 2))
        self.game.play_step()
        self.assertEqual((rock.current_mana, rock.mana_points), (3, 0))
        before = battle.unit_cells(rock)
        perform(battle, type="move", unit_id=rock.unit_id, x=5, y=4)
        self.assertEqual(len(before), 4)
        self.assertEqual({Position(p.x + 2, p.y) for p in before}, set(battle.unit_cells(rock)))
        self.assertEqual((rock.normal_move_steps_used, rock.normal_move_actions_used), (2, 1))

    def test_grow_obstacle_blocks_non_anchor_corner(self):
        battle = self.start("grow", 2)
        rock, warrior = battle.player_units(1)[0], battle.player_units(2)[0]
        warrior.position = Position(6, 5)  # Bottom-right cell of planned 2 × 2 footprint.
        with self.assertRaises(ActionError):
            perform(battle, type="move", unit_id=rock.unit_id, x=5, y=4)
        self.assertEqual(rock.normal_move_actions_used, 0)

    def test_guardian_damage_cap_is_a_trait(self):
        for cap, remaining in ((True, 0.875), (False, 0.5)):
            with self.subTest(cap=cap):
                battle = self.start("giant")
                guard = find(battle, "excel_r101")
                if not cap:
                    # Isolate the effect of this one trait in the hypothetical example.
                    guard.traits = [t for t in guard.traits if t.name != "山岗厚重"]
                perform(battle, **lessons.next_action(self.snapshot()))
                self.assertEqual(guard.current_hp, remaining)

    def test_mount_step_off_and_remount_lower_cell(self):
        battle = self.start("mount", 1)
        horse, rider = find(battle, "corpse_zombie_horse"), find(battle, "excel_r102")
        self.assertEqual(rider.mounted_on_unit_id, horse.unit_id)
        self.assertEqual((horse.normal_move_actions_used, rider.normal_move_actions_used), (1, 0))
        self.game.play_step()
        self.assertIsNone(rider.mounted_on_unit_id)
        self.assertEqual((horse.position, rider.position), (Position(4, 4), Position(5, 4)))
        self.assertEqual((horse.normal_move_actions_used, rider.normal_move_actions_used), (1, 1))
        advance(battle, 2)
        perform(battle, type="move", unit_id=rider.unit_id, x=4, y=5)
        self.assertEqual((rider.mounted_on_unit_id, rider.position), (horse.unit_id, Position(4, 5)))

    def test_bind_pierces_shield_but_not_magic_immunity(self):
        for immune in (False, True):
            with self.subTest(immune=immune):
                battle = self.start("possession")
                snake, warrior = battle.player_units(1)[0], battle.player_units(2)[0]
                warrior.add_temporary_shields(1)
                warrior.magic_immunity = immune
                perform(battle, **lessons.next_action(self.snapshot()))
                self.assertEqual(getattr(snake, "attached_to_unit_id", None), None if immune else warrior.unit_id)
                self.assertEqual(warrior.total_shields(), 1 if immune else 0)

    def test_bound_snake_follows_then_lands(self):
        battle = self.start("possession", 1)
        snake, warrior = battle.player_units(1)[0], battle.player_units(2)[0]
        self.assertEqual(snake.attached_to_unit_id, warrior.unit_id)
        self.assertFalse(battle.unit_can_be_selected(snake, actor=warrior)[0])
        perform(battle, type="attack", unit_id=snake.unit_id, target_unit_id=warrior.unit_id)
        self.assertEqual(warrior.current_hp, 0.75)
        advance(battle)
        perform(battle, type="move", unit_id=warrior.unit_id, x=6, y=4)
        self.assertEqual(snake.position, warrior.position)
        advance(battle)
        self.assertEqual(snake.get_status("双头蛇捆绑").duration, 1)
        advance(battle)
        self.assertIsNone(snake.get_status("双头蛇捆绑"))
        self.assertEqual((snake.position, warrior.position), (Position(5, 3), Position(6, 4)))

    def test_copy_hides_clone_labels_and_pays_for_its_own_skill(self):
        battle = self.start("copy", 2)
        actor, twin = find(battle, "excel_r083"), find(battle, "dragon_rider_copy")
        clones = [u for u in battle.player_units(1) if u.is_clone]
        self.assertEqual(len(clones), 3)
        self.assertTrue(all(not u.turn_ready for u in [twin, *clones]))
        enemy = battle_state_for_viewer(battle, 2)["units"]
        self.assertEqual(sum(u["name"] == "D。龙骑" and not u["is_clone"] for u in enemy), 5)
        self.assertEqual((actor.current_mana, twin.current_mana), (3.5, 5))
        advance(battle, 2)
        self.assertTrue(all(u.turn_ready and u.cannot_attack and u.cannot_use_skills for u in clones))
        for unit, expected in ((actor, (2.5, 5)), (twin, (2.5, 4))):
            perform(battle, type="skill", skill_code="shensu", unit_id=unit.unit_id)
            self.assertEqual((actor.current_mana, twin.current_mana), expected)

    def test_crow_cost_reset_and_first_move(self):
        battle = self.start("summon", 3)
        owner = find(battle, "excel_r324")
        self.assertEqual((owner.name, owner.current_mana), ("邪恶英雄。超级信鸦", 5))
        self.game.play_step()
        bird = find(battle, "super_messenger_crow")
        skill = owner.get_skill("super_messenger_crow")
        self.assertEqual((bird.name, skill.uses_this_turn, owner.current_mana), ("报信乌鸦", 4, 4.5))
        with self.assertRaises(ActionError):
            perform(battle, type="move", unit_id=bird.unit_id, x=2, y=3)
        advance(battle, 2)
        self.assertEqual(skill.uses_this_turn, 0)
        perform(battle, type="move", unit_id=bird.unit_id, x=2, y=3)
        self.assertEqual(bird.position, Position(2, 3))

    @unittest.skipUnless(shutil.which("node"), "Node.js required for lesson examples")
    def test_examples_accept_current_and_finished_snapshots(self):
        snapshots = {}
        for name, count in dict(stealth=3, immunity=3, grow=3, giant=1, mount=2, possession=1, copy=2, summon=4).items():
            self.start(name)
            snapshots[name] = [None, self.snapshot()["battle"]]
            for _ in range(count):
                self.game.play_step()
                snapshots[name].append(self.snapshot()["battle"])
        script = """
        import assert from "node:assert/strict";
        import {readFileSync} from "node:fs";
        import {labExample} from "./static/tactical/lesson-lab.js";
        for (const [id, frames] of Object.entries(JSON.parse(readFileSync(0, "utf8")))) {
            for (const battle of frames) {
                const example = labExample(id, battle);
                assert(!/NaN|undefined|学员|独自守山口|巡逻队|夜巡|山岗厚重|威压/.test(JSON.stringify(example)));
                assert(example.pages.some(p => p.choice));
                for (const {title, lines, board, choice} of example.pages) {
                    assert(title && lines.length);
                    if (board) assert(board.cells.every(({x,y}) => x < board.width && y < board.height));
                    if (choice) assert.equal(choice.options.filter(o => o.correct).length, 1);
                }
            }
        }
        assert.equal(labExample("other", null), null);
        """
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=Path(__file__).resolve().parents[1],
            text=True, encoding="utf-8", capture_output=True, input=json.dumps(snapshots),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
