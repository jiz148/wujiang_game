"""Exercise practice through the real match input and public room views."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError
from wujiang.tactical.rooms.tutorial_practice import practice_command, public_practice, start_practice


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.room = GameRoom("TEST01", mode="classic")
        _, self.token = self.room.create_host("练习者", account_user_id=1)

    def setup_practice(self, **settings):
        args = {"red": ["excel_r188"], "blue": ["excel_r158"], **settings}
        start_practice(self.room, self.token, args)
        self.red = self.room.battle.player_units(1)[0].unit_id
        self.blue = self.room.battle.player_units(2)[0].unit_id

    def view(self):
        return self.room.serialize_state(self.token, advance_due=False)

    def edit(self, command, **options):
        practice_command(self.room, self.token, {"command": command, **options})

    def test_private_only_and_input_validation(self):
        self.assertIsNone(public_practice(self.room))
        with self.assertRaises(RoomError):
            self.edit("refill")
        for bad in ([], ["unknown"], ["excel_r188"] * 21, "excel_r188", [{}]):
            with self.subTest(roster=bad), self.assertRaises(RoomError):
                self.setup_practice(red=bad)
        self.setup_practice(red=["excel_r188", "excel_r158"], size=12)
        self.assertEqual(self.room.battle.width, 12)
        self.assertEqual(self.room.battle.round_limit, 30)
        self.assertEqual(len(self.room.battle.player_units(1)), 2)
        self.assertIsNone(self.room.battle.on_replay_checkpoint)
        with self.assertRaises(RoomError):
            practice_command(self.room, "not-the-host", {"command": "reset"})
        with self.assertRaises(RoomError):
            self.edit("ai", ai="false")
        with self.assertRaises(RoomError):
            self.edit("replay")

    def test_manual_host_acts_as_both_teams_including_reactions(self):
        self.setup_practice()
        self.edit("place", unit_id=self.red, x=3, y=4)
        self.edit("place", unit_id=self.blue, x=4, y=4)
        self.assertEqual(self.view()["room"]["viewer_player_id"], 2)
        self.room.perform_action(self.token, {"type": "end_turn"})
        self.assertEqual(self.view()["room"]["viewer_player_id"], 1)
        self.room.perform_action(self.token, {
            "type": "attack", "unit_id": self.red, "target_unit_id": self.blue,
        })
        response = self.view()
        self.assertEqual(response["battle"]["pending_chain"]["current_unit_id"], self.blue)
        self.assertEqual(response["room"]["viewer_player_id"], 2)
        self.assertFalse(response["room"]["practice"]["editable"])
        with self.assertRaises(RoomError):
            self.edit("place", unit_id=self.blue, x=5, y=4)
        self.room.perform_action(self.token, {
            "type": "chain_react", "unit_id": self.blue, "action_code": "protection",
        })
        self.assertEqual(self.room.battle.get_unit(self.blue).get_skill("protection").uses_this_turn, 1)
        self.assertEqual(self.view()["room"]["viewer_player_id"], 1)
        self.assertEqual(self.room.host_player_id, 1)
        self.assertFalse(self.room.seats[2].is_human)

    def test_ai_takeover_and_hand_back_cancel_the_pending_action(self):
        self.setup_practice()
        self.edit("ai", ai=True)
        view = self.view()["room"]
        self.assertEqual(view["viewer_player_id"], 1)
        self.assertTrue(view["practice"]["ai"])
        self.assertFalse(view["practice"]["editable"])
        self.assertIsNotNone(self.room.pending_simulation_action)
        self.edit("ai", ai=False)
        self.assertIsNone(self.room.pending_simulation_action)
        self.assertTrue(public_practice(self.room)["editable"])
        self.assertEqual(self.view()["room"]["viewer_player_id"], 2)
        self.room.perform_action(self.token, {"type": "end_turn"})
        self.assertEqual(self.view()["room"]["viewer_player_id"], 1)

    def test_drag_checks_the_entire_footprint_without_spending_a_move(self):
        self.setup_practice(red=["excel_r101"])
        original = self.room.battle
        for x, y in ((8, 0), (6, 4), (True, 0), (-1, 4)):
            with self.subTest(position=(x, y)), self.assertRaises(RoomError):
                self.edit("place", unit_id=self.red, x=x, y=y)
            self.assertIs(self.room.battle, original)
        version = self.room.battle_input_version()
        self.edit("place", unit_id=self.red, x=3, y=1, input_version=version)
        unit = self.room.battle.get_unit(self.red)
        self.assertEqual(unit.position, Position(3, 1))
        self.assertEqual(len(self.room.battle.unit_cells(unit)), 9)
        self.assertFalse(unit.move_used)
        self.assertEqual(unit.normal_move_steps_used, 0)
        with self.assertRaises(RoomError):
            self.edit("reset", input_version=version)

    def test_refill_and_recharge_cover_independent_body_cells(self):
        self.setup_practice(red=["excel_r171"])
        unit = self.room.battle.get_unit(self.red)
        body = next(c for c in unit.iter_components() if c.public_cell_health(self.room.battle))
        body.add_cell(unit.position.offset(0, 1))
        body.set_cell_current_hp(self.room.battle, unit, unit.position, 0.25)
        body.used_attack_offsets.add((0, 0))
        self.edit("refill")
        self.edit("recharge")
        unit = self.room.battle.get_unit(self.red)
        body = next(c for c in unit.iter_components() if c.public_cell_health(self.room.battle))
        self.assertEqual(unit.current_hp, 2)
        self.assertEqual([cell["hp"] for cell in body.public_cell_health(self.room.battle)], [1, 1])
        self.assertFalse(body.used_attack_offsets)

    def test_refill_reset_cooldowns_and_restore_saved_position_even_after_game_over(self):
        self.setup_practice()
        start = self.room.battle.get_unit(self.red).position
        self.edit("place", unit_id=self.red, x=3, y=4)
        unit = self.room.battle.get_unit(self.red)
        unit.current_hp = 0.25
        unit.current_mana = 0
        unit.move_used = True
        unit.attacks_used = unit.normal_move_steps_used = unit.normal_move_actions_used = 1
        skill = unit.skills[0]
        skill.cooldown_remaining = skill.uses_this_turn = skill.uses_this_battle = 1
        self.edit("save")
        self.edit("refill")
        self.assertTrue(public_practice(self.room)["has_bookmark"])
        unit = self.room.battle.get_unit(self.red)
        self.assertEqual(unit.current_hp, unit.max_health)
        self.assertEqual(unit.current_mana, unit.max_mana())
        self.assertEqual(unit.attacks_used, 1)
        self.edit("recharge")
        unit = self.room.battle.get_unit(self.red)
        self.assertFalse(unit.move_used)
        self.assertEqual((unit.attacks_used, unit.normal_move_steps_used, unit.normal_move_actions_used), (0, 0, 0))
        skill = unit.skills[0]
        self.assertEqual((skill.cooldown_remaining, skill.uses_this_turn, skill.uses_this_battle), (0, 0, 0))
        first = self.room.current_match_id
        self.room.battle.winner = 2
        self.room.status = "finished"
        self.edit("replay")
        self.assertNotEqual(self.room.current_match_id, first)
        self.assertIsNone(self.room.battle.winner)
        unit = self.room.battle.get_unit(self.red)
        self.assertEqual((unit.position, unit.current_hp, unit.current_mana), (Position(3, 4), 0.25, 0))
        self.assertEqual(unit.skills[0].uses_this_battle, 1)
        self.edit("reset")
        self.assertEqual(self.room.battle.get_unit(self.red).position, start)
        self.edit("replay")
        self.assertEqual(self.room.battle.get_unit(self.red).position, Position(3, 4))


if __name__ == "__main__":
    unittest.main()
