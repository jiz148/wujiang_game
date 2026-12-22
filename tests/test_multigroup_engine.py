"""Team survival, off-turn ownership and chain input across multiple factions."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import QueuedAction
from wujiang.tactical.heroes.registry import RoomBattleEntry, create_room_battle
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError
from wujiang.tactical.rooms.postgame import build_postgame_summary


class MultigroupEngineTests(unittest.TestCase):
    def battle(self):
        return create_room_battle(entries_by_team={
            team: [RoomBattleEntry("elite_soldier", team, 5 - team)] for team in (1, 2, 3, 4)
        })

    def test_last_team_survives_even_when_red_and_blue_are_both_gone(self):
        battle = self.battle()
        for team in (1, 2, 3):
            battle.hero_units(team)[0].alive = False
            battle.cleanup_dead_units()
            self.assertEqual(battle.winner, 4 if team == 3 else None)
        postgame = build_postgame_summary(battle, None)
        self.assertEqual(postgame["winner_team_name"], "紫队")
        self.assertEqual([row["team_id"] for row in postgame["team_stats"]], [1, 2, 3, 4])

    def test_round_limit_chooses_only_surviving_teams(self):
        battle = self.battle()
        active = battle.active_player
        remaining = [team for team in battle.team_ids if team != active]
        battle.surrender_team(remaining[0], "A")
        battle.hero_units(remaining[1])[0].alive = False
        battle.cleanup_dead_units()
        battle.turn_timeout_limit = 1
        with patch("wujiang.tactical.engine.core.random.choice", return_value=remaining[2]) as draw:
            battle.end_turn()
        draw.assert_called_once_with(tuple(sorted([active, remaining[2]])))
        self.assertEqual(battle.winner, remaining[2])
        self.assertEqual(battle.win_reason_code, "turn_limit")

    def test_area_reactions_hand_off_input_to_each_affected_team(self):
        battle = self.battle()
        source = battle.hero_units(4)[0]
        targets = [battle.hero_units(team)[0] for team in (1, 3)]
        ids = [unit.unit_id for unit in targets]
        action = QueuedAction(action_type="attack", actor_id=source.unit_id, display_name="范围攻击",
                              speed=1, payload={}, target_unit_ids=ids, source_player_id=4, hostile=True,
                              immediate_reaction_recipient_ids=tuple(ids))
        for unit in targets:
            unit.has_block_counter = True
        window = battle.create_reaction_window(action)
        self.assertCountEqual(window.pending_reactor_ids, ids)
        battle.pending_chain = window
        first = window.pending_reactor_ids.pop(0)
        self.assertEqual(window.reactive_player_id, battle.get_unit(first).player_id)
        battle.advance_reaction_window()
        self.assertEqual(battle.to_public_dict()["input_player"], battle.get_unit(window.current_unit_id()).player_id)
        self.assertNotEqual(window.reactive_player_id, battle.get_unit(first).player_id)

    def test_ally_can_use_instant_but_not_end_teammates_turn(self):
        room = GameRoom("INSTANT", mode="classic", seat_count=3)
        tokens = [room.create_host("A")[1], room.join("B")[1], room.join("C")[1]]
        room.set_seat_team(tokens[0], 2, 2)
        room.set_seat_team(tokens[0], 3, 1)
        for token, code in zip(tokens, ("bard", "ellie", "n")):
            room.set_roster(token, [code])
        room.start_battle(tokens[0])
        battle = room.battle
        actor = next(unit for unit in battle.hero_units(1) if unit.hero_code == "n")
        actor.mana_points = 2
        self.assertEqual(battle.current_turn_unit().owner_seat_id, 1)
        view = room.serialize_state(tokens[2], advance_due=False)["battle"]
        self.assertEqual({u["name"]: u["owner_seat_id"] for u in view["units"]},
                         {"吟游诗人": 1, "艾莉": 2, "N": 3})
        options = view["active_units"][0]["actions"]["actions"]
        self.assertEqual([a["name"] for a in options if a["available"]], ["磁力波"])
        with self.assertRaises(RoomError):
            room.perform_action(tokens[2], {"type": "end_turn"})
        cells = actor.get_skill("magnetic_wave").patterns(battle, actor)[0]
        room.perform_action(tokens[2], {"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": "magnetic_wave", "cells": [p.to_dict() for p in cells]})
        self.assertEqual(actor.mana_points, 0)
        self.assertEqual(battle.current_turn_unit().owner_seat_id, 1)

