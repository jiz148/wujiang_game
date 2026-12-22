"""Play the guided lessons through the same public actions as the browser."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError
from wujiang.tactical.rooms.tutorial_scenes import LESSONS


def next_action(snapshot):
    """One deterministic solution based solely on what the client receives."""
    step = snapshot["room"]["tutorial"]["step_id"]
    battle = snapshot["battle"]
    friends = [u for u in battle["units"] if u["player_id"] == 1]
    enemy = next((u["id"] for u in battle["units"] if u["player_id"] == 2), None)
    active = battle["active_turn_unit_id"]
    hero = friends[0]

    def move(x, y, uid=active):
        return dict(type="move", unit_id=uid, x=x, y=y)

    def skill(code, **args):
        return dict(type="skill", unit_id=active, skill_code=code, **args)

    def response(code, **args):
        return dict(type="chain_react", unit_id=hero["id"], action_code=code, **args)

    if step == "select_unit":
        return dict(type="select_unit", unit_id=active)
    if step in ("end_turn", "yield", "jump_end", "wait", "return", "yield_control", "equip_wait", "equip_ally", "round_end"):
        return dict(type="end_turn")
    if step == "jump":
        return skill("fly_leap", x=4, y=4)
    if step == "chase" and hero["position"]["x"] == 4:
        return move(5, 4)
    if step == "investigate" and hero["position"]["x"] == 2:
        return move(4, 4)
    if step == "test_attack":
        enemy = next(u["id"] for u in battle["units"] if u["hero_code"] == "excel_r088")
    if step in ("basic_attack", "first_strike", "chase", "investigate", "detect", "test_attack") or (
        step == "combo" and hero["mana"] == 2 and not hero["attacks_used"]
    ):
        return dict(type="attack", unit_id=active, target_unit_id=enemy)
    if step in ("finish", "combo", "area", "many_cells", "test_magic"):
        top = 4 if step == "many_cells" else 3
        return skill("remote_dragon_breath", cells=[dict(x=x, y=y) for y in (top, top+1) for x in (5, 6)])
    if step in ("reaction", "support", "together"):
        targets = friends if step == "together" else [friends[-1]]
        return response("light_wall", target_unit_ids=[u["id"] for u in targets])
    if step == "protect":
        return response("protection")
    if step == "dodge":
        return response("evasion", x=3, y=4)
    if step in ("repel", "store"):
        return response("knockback")
    destinations = {
        "move": (4, 3), "approach": (6, 4), "position": (3, 4),
        "large_move": (4, 4), "dismount": (5, 4), "controlled_move": (5, 3), "snow_move": (7, 4),
    }
    if step in destinations:
        return move(*destinations[step])
    if step in ("pierce", "destroy"):
        x = 7 if step == "pierce" else 5
        return skill("pierce", cells=[dict(x=x, y=4), dict(x=x+1, y=4)])
    if step == "grow":
        return skill("rock_grow", option_code="se")
    if step == "ride":
        return move(4, 4, next(u["id"] for u in friends if u["is_summon"]))
    if step == "clone":
        return skill("dragon_rider_split", cells=[dict(x=4, y=4)])
    if step == "split":
        return skill("split", cells=[dict(x=x, y=3) for x in (3, 4, 2)])
    if step == "summon_three":
        return skill("super_messenger_crow", x=2+len(friends), y=3)
    if step in ("summon_paid", "outnumber"):
        return skill("super_messenger_crow", x=3 if step == "summon_paid" else 4, y=4)
    if step == "spend":
        return skill("deadly_bow", choice_code="east", cells=[dict(x=3, y=4)])
    if step == "trait":
        return dict(type="damage_choice", unit_id=battle["pending_damage_choice"]["unit_id"], target_unit_id="0")
    if step == "forge":
        return skill("forge_avalon", x=4, y=4)
    if step == "sword":
        return dict(
            type="skill", skill_code="sword_equip", unit_id=next(u["id"] for u in friends if u["is_summon"]),
            target_unit_id=friends[1]["id"],
        )
    if step in ("eye", "take", "bind"):
        return skill({"eye": "kotaro_heaven_eye", "take": "soul_control", "bind": "double_snake_bind"}[step], target_unit_id=enemy)
    return skill({
        "speed": "shensu", "harden": "harden", "hide": "stealth", "dive": "drill_underground",
        "reveal": "red_charge", "charge": "red_charge", "snow": "big_avalanche",
    }[step])


class TutorialLessonTests(unittest.TestCase):
    def start(self, lesson):
        self.room = GameRoom("QATUT1", mode="classic")
        _, self.token = self.room.create_host("Tester", account_user_id=3)
        self.room.start_tutorial_lesson(self.token, lesson)

    def play_step(self, **overrides):
        action = {**next_action(self.room.serialize_state(self.token)), **overrides}
        if action["type"] == "select_unit":
            self.room.tutorial_select_unit(self.token, action["unit_id"])
        else:
            self.room.perform_action(self.token, action)

    @patch.object(GameRoom, "_resolve_ai_until_human_input", side_effect=AssertionError("Unexpected AI turn"))
    def test_solutions_from_client_snapshots(self, ai):
        self.assertEqual(21, len(LESSONS))
        for lesson_id, lesson in LESSONS.items():
            with self.subTest(lesson_id=lesson_id):
                self.start(lesson_id)
                for _ in range(12):
                    self.play_step()
                    guide = self.room.serialize_state(self.token)["room"]["tutorial"]
                    if guide["completed_at"]:
                        break
                self.assertIsNotNone(guide["completed_at"])
                self.assertEqual(guide["completed_step_ids"], [s.id for s in lesson.steps])
                self.assertEqual("complete", guide["step_id"])
                battle = self.room.battle
                self.assertIsNone(battle.pending_chain)
                self.assertIsNone(battle.pending_damage_choice)
                self.assertIsNone(battle.current_respawn_prompt())
                if lesson_id in {"first_duel", "actions", "graduate", "stealth", "counters", "final_round"}:
                    self.assertEqual(1, battle.winner)
                if lesson_id == "final_round":
                    self.assertEqual(30, battle.round_number)
                if lesson_id == "support":
                    self.assertEqual([1, 1], [u.current_hp for u in battle.player_units(1)])
                if lesson_id in {"copy", "summon"}:
                    self.assertEqual(5, len(battle.player_units(1)))
                if lesson_id == "revive":
                    self.assertEqual("excel_r108", battle.current_turn_unit().hero_code)
                if lesson_id == "grow":
                    self.assertEqual(4, len(battle.unit_cells(battle.current_turn_unit())))
                    self.assertEqual(0, battle.current_turn_unit().mana_points)
        ai.assert_not_called()

    def test_first_duel_invalid_actions_retry_chain_and_skip(self):
        self.start("first_duel")
        with self.assertRaises(RoomError):
            self.room.perform_action(self.token, {"type": "end_turn"})
        self.play_step()
        with self.assertRaises(RoomError):
            self.play_step(x=3)
        for _ in range(3):
            self.play_step()
        old_version = self.room.battle_input_version()
        self.room.retry_tutorial_checkpoint(self.token)
        self.assertEqual("reaction", self.room.tutorial_public_state()["step_id"])
        self.assertIsNotNone(self.room.battle.pending_chain)
        with self.assertRaises(RoomError):
            self.play_step(_input_version=old_version)
        self.room.perform_action(self.token, {"type": "chain_skip"})
        self.assertEqual(.5, self.room.battle.current_turn_unit().current_hp)
        enemy = self.room.battle.player_units(2)[0]
        self.room.perform_action(self.token, {
            "type": "attack", "unit_id": self.room.battle.active_turn_unit_id, "target_unit_id": enemy.unit_id,
        })
        self.assertEqual(1, self.room.battle.winner)
        self.assertIsNotNone(self.room.tutorial_public_state()["completed_at"])

    def test_bad_aim_or_incomplete_protection_does_not_spend_mana(self):
        for lesson_id in ("aim", "support"):
            with self.subTest(lesson=lesson_id):
                self.start(lesson_id)
                for _ in range(3):
                    self.play_step()
                actor = self.room.battle.player_units(1)[0]
                mana = actor.current_mana
                with self.assertRaises(RoomError):
                    if lesson_id == "aim":
                        self.play_step(cells=[dict(x=x, y=y) for x in (5, 6) for y in (4, 5)])
                    else:
                        self.play_step(target_unit_ids=[actor.unit_id, actor.unit_id])
                self.assertEqual(mana, actor.current_mana)
                self.play_step()
                self.assertIsNotNone(self.room.tutorial_public_state()["completed_at"])

    def test_aim_review_can_replay_only_the_last_breath(self):
        self.start("aim")
        for _ in range(3):
            self.play_step()
        mana = self.room.battle.current_turn_unit().current_mana
        self.play_step()
        review = self.room.tutorial_public_state()
        self.assertIsNone(self.room.battle.winner)
        self.assertEqual("complete", review["step_id"])
        self.assertEqual([], review["step"]["allowed"])
        self.assertTrue(review["can_retry_checkpoint"])
        self.room.retry_tutorial_checkpoint(self.token)
        step = self.room.tutorial_public_state()
        self.assertIsNone(step["completed_at"])
        self.assertEqual("area", step["step_id"])
        self.assertEqual(["remote_dragon_breath"], step["step"]["allowed"])
        self.assertEqual(mana, self.room.battle.current_turn_unit().current_mana)
        self.play_step()
        self.assertIsNotNone(self.room.tutorial_public_state()["completed_at"])

    def test_graduate_learns_attack_reset_and_recovers_from_wrong_order(self):
        self.start("graduate")
        self.play_step()
        self.assertEqual(0, self.room.battle.current_turn_unit().attacks_used)
        self.play_step()
        self.assertEqual(9, self.room.battle.current_turn_unit().current_mana)
        self.play_step()
        self.assertEqual("investigate", self.room.tutorial_public_state()["step_id"])
        self.room.perform_action(self.token, {
            "type": "skill", "unit_id": self.room.battle.active_turn_unit_id, "skill_code": "harden",
        })
        self.play_step()
        self.play_step()
        guide = self.room.tutorial_public_state()
        self.assertIsNone(guide["completed_at"])
        self.assertIn("免伤", guide["step"]["instruction"])
        self.assertEqual(1, self.room.battle.player_units(2)[0].current_hp)
        self.room.retry_tutorial_checkpoint(self.token)
        self.assertEqual("investigate", self.room.tutorial_public_state()["step_id"])
        self.play_step()
        self.play_step()
        self.assertEqual(1, self.room.battle.winner)

    def test_multicell_mount_and_sword_require_the_right_targets(self):
        self.start("mount")
        with self.assertRaises(RoomError):
            self.play_step(unit_id=self.room.battle.active_turn_unit_id)
        self.play_step()
        with self.assertRaises(RoomError):
            self.play_step(x=4, y=5)
        self.play_step()
        self.assertIsNone(self.room.battle.current_turn_unit().mounted_on_unit_id)
        self.start("equip")
        for _ in range(3):
            self.play_step()
        with self.assertRaises(RoomError):
            self.play_step(target_unit_id=self.room.battle.active_turn_unit_id)
        self.play_step()
        self.assertIsNotNone(self.room.tutorial_public_state()["completed_at"])

    def test_summons_and_points_have_live_progress(self):
        self.start("summon")
        for count in range(3):
            self.assertIn(f"{count}/3", self.room.tutorial_public_state()["step"]["instruction"])
            self.play_step()
        self.assertEqual("summon_paid", self.room.tutorial_public_state()["step_id"])
        mana = self.room.battle.current_turn_unit().current_mana
        self.play_step()
        self.assertEqual(mana - .5, self.room.battle.current_turn_unit().current_mana)
        self.start("grow")
        self.play_step()
        soldier = self.room.battle.current_turn_unit()
        self.assertEqual(1, soldier.current_hp)
        self.assertEqual(2, soldier.mana_points)


if __name__ == "__main__":
    unittest.main()
