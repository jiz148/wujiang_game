"""Single-cell instant moves, from a live reaction window through settlement."""

import unittest
from unittest import mock

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.dimension_walker import DimensionPortal
from wujiang.tactical.heroes.hisoka_r156 import HisokaStickyStatus
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms import ai, simple_ai
from wujiang.tactical.rooms.tendency import decide


class InstantMoveReactions(unittest.TestCase):
    def board(self, code="excel_r306", *, portal=False, immobilized=False, mana=10.5):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r048", code)
        battle.width = battle.height = 11
        attacker, actor = battle.hero_units(1)[0], battle.hero_units(2)[0]
        attacker.position, actor.position = Position(5, 1), Position(4, 1)
        attacker.current_mana = 0
        attacker.max_health = attacker.current_hp = 10
        if code == "excel_r306":
            actor.add_status(HisokaStickyStatus(), source=attacker)
            actor.current_mana = mana
        if portal:
            battle.summon_unit(DimensionPortal(2), Position(7, 5), summoner=actor)
        if immobilized:
            actor.cannot_move = True
        battle.perform_action({"type": "attack", "unit_id": attacker.unit_id, "target_unit_id": actor.unit_id})
        return battle, actor, attacker

    def option(self, battle, actor, code):
        return next(entry for entry in battle.reaction_snapshot_for(actor)["actions"]
                    if entry["action_code"] == code)

    def test_normal_move_lock_does_not_hide_storm_landing_or_allow_empty_confirmation(self):
        battle, actor, attacker = self.board()
        self.assertTrue(actor.cannot_normal_move)
        self.assertFalse(actor.cannot_move)
        preview = self.option(battle, actor, "electronic_storm")["preview"]
        self.assertTrue(preview["requires_target"])
        self.assertEqual(preview["cells"], actor.get_skill("electronic_storm").preview(battle, actor)["cells"])
        self.assertNotIn(attacker.position.to_dict(), preview["cells"])
        self.assertNotIn({"x": 6, "y": 2}, preview["cells"])
        base = {"type": "chain_react", "unit_id": actor.unit_id, "action_code": "electronic_storm"}
        for invalid in ({}, {"x": 4}, attacker.position.to_dict(), {"x": 6, "y": 2}):
            with self.assertRaises(ActionError):
                battle.perform_action({**base, **invalid})
            self.assertEqual(actor.current_mana, 10.5)
            self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)
        landing = {"x": 4, "y": 0}
        self.assertIn(landing, preview["cells"])
        battle.perform_action({**base, **landing})
        self.assertIsNone(battle.pending_chain)
        self.assertEqual((actor.position, actor.current_mana, actor.current_hp),
                         (Position(4, 0), 9.5, actor.max_health))

    def test_storm_can_cross_attacker_and_pay_for_five_cells(self):
        battle, actor, attacker = self.board()
        landing = {"x": 9, "y": 1}
        self.assertIn(landing, self.option(battle, actor, "electronic_storm")["preview"]["cells"])
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "electronic_storm", **landing})
        self.assertEqual((actor.position, actor.current_mana), (Position(9, 1), 5.5))
        self.assertLess(attacker.current_hp, 10)
        self.assertEqual(actor.current_hp, actor.max_health)

    def test_storm_does_not_offer_or_charge_unaffordable_landing(self):
        battle, actor, _ = self.board(mana=1.5)
        preview = self.option(battle, actor, "electronic_storm")["preview"]
        self.assertIn({"x": 4, "y": 0}, preview["cells"])
        self.assertNotIn({"x": 4, "y": 3}, preview["cells"])
        with self.assertRaises(ActionError):
            battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                                   "action_code": "electronic_storm", "x": 4, "y": 3})
        self.assertEqual(actor.current_mana, 1.5)
        self.assertEqual(battle.pending_chain.current_unit_id(), actor.unit_id)

    def test_no_move_offer_without_a_landing(self):
        for code, skill in (("excel_r306", "electronic_storm"), ("excel_r115", "dimension_teleport")):
            battle, actor, _ = self.board(code, immobilized=code == "excel_r306")
            self.assertNotIn(skill, [entry["action_code"] for entry in battle.reaction_snapshot_for(actor)["actions"]])

    def test_ai_submits_offered_landing_and_moves(self):
        for code, skill in (("excel_r306", "electronic_storm"), ("excel_r107", "electronic_train"),
                            ("excel_r115", "dimension_teleport")):
            for route in (ai, simple_ai, decide):
                with self.subTest(skill=skill, route=route.__name__):
                    battle, actor, _ = self.board(code, portal=code == "excel_r115")
                    option = self.option(battle, actor, skill)
                    action = route.choose_chain_reaction(battle, actor, [option], "standard")
                    self.assertIsNotNone(action)
                    self.assertEqual(action["action_code"], skill)
                    destination = Position(action["x"], action["y"])
                    self.assertIn(destination.to_dict(), option["preview"]["cells"])
                    battle.perform_action(action)
                    self.assertEqual(actor.position, destination)
                    self.assertEqual(actor.current_hp, actor.max_health)
