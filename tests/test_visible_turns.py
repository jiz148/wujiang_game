"""Room-facing turn previews should preserve the engine cursor and each viewer's vision."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.first_five import MedusaSummon
from wujiang.tactical.heroes.mechanics.clone_split import StandardCloneSummon
from wujiang.tactical.heroes.registry import RoomBattleEntry, create_battle, create_room_battle
from wujiang.tactical.rooms.multiplayer import GameRoom, battle_state_for_viewer


class VisibleTurnsTests(unittest.TestCase):
    def test_room_chain_keeps_the_attackers_turn_and_maps_different_teammates(self):
        room = GameRoom("TURNS1", seat_count=4)
        _, host = room.create_host("听风")
        room.join("云中客")
        _, viewer = room.join("林间有鹿")
        room.join("山海")
        room.set_seat_team(host, 2, 2)
        room.set_seat_team(host, 3, 1)
        room.set_seat_team(host, 4, 1)
        room.status = "battle"
        battle = room.battle = create_room_battle(
            [RoomBattleEntry("excel_r256", 1, 1), RoomBattleEntry("excel_r295", 1, 3),
             RoomBattleEntry("excel_r126", 1, 4)],
            [RoomBattleEntry("excel_r045", 2, 2)], mode="bp", board_width=10, board_height=10,
        )
        by_seat = {unit.owner_seat_id: unit for unit in battle.all_units()}
        for seat, position in enumerate(((5, 4), (4, 4), (6, 4), (5, 6)), 1):
            by_seat[seat].position = Position(*position)
        for _ in range(3):
            battle.end_turn()
        battle.perform_action({"type": "attack", "unit_id": by_seat[2].unit_id,
                               "target_unit_id": by_seat[1].unit_id})
        battle.perform_action({"type": "chain_react", "unit_id": by_seat[1].unit_id,
                               "action_code": "shield_bash"})
        room.seats[2].ai_takeover = True
        before = battle.to_public_dict()
        payload = room.serialize_state(viewer, advance_due=False)
        self.assertEqual(payload["room"]["active_seat_id"], 3)
        turns = payload["battle"]["turn_preview"]
        self.assertEqual([item["seat_id"] for item in turns[:5]], [2, 3, 1, 4, 2])
        self.assertEqual([item["team_id"] for item in turns[:5]], [2, 1, 1, 1, 2])
        self.assertNotIn("turn_preview", before)
        self.assertEqual(battle.to_public_dict(), before)

    def test_hidden_turns_cannot_be_located_in_the_queue_or_caption(self):
        battle = create_battle("dark_human", "bard")
        dark = battle.player_units(1)[0]
        if battle.current_turn_unit() is not dark:
            battle.end_turn()
        battle.perform_action({"type": "skill", "unit_id": dark.unit_id, "skill_code": "stealth"})
        self.assertEqual(battle_state_for_viewer(battle, 1)["turn_preview"][0]["unit_id"], dark.unit_id)
        for viewer in (None, 2):
            state = battle_state_for_viewer(battle, viewer)
            self.assertEqual(state["turn_preview"][0], dict(kind="unknown", unit_id=None, team_id=None,
                                                            seat_id=None, extra=False))
            self.assertIsNone(state["active_turn_unit_id"])
            self.assertIsNone(state["active_turn_unit_name"])
            self.assertNotIn(dark.unit_id, state["turn_order_unit_ids"])
        battle.end_turn()
        rival = battle_state_for_viewer(battle, 2)
        self.assertEqual(rival["turn_preview"][1]["kind"], "unknown")
        self.assertIsNone(rival["next_turn_unit_id"])
        self.assertIsNone(rival["next_turn_unit_name"])

    def test_disguised_original_is_not_a_map_target(self):
        battle = create_battle("ellie", "bard")
        source = battle.current_turn_unit()
        clone = StandardCloneSummon(source.player_id, source)
        battle.summon_unit(clone, Position(4, 4), summoner=source)
        rival = battle_state_for_viewer(battle, 3 - source.player_id)
        self.assertEqual(rival["turn_preview"][0]["kind"], "unknown")
        owner = battle_state_for_viewer(battle, source.player_id)
        self.assertEqual(owner["turn_preview"][0]["unit_id"], source.unit_id)

    def test_control_handoff_keeps_the_regular_cursor(self):
        battle = create_room_battle([RoomBattleEntry("ellie", 1, 3)], [RoomBattleEntry("bard", 2, 2)])
        first, second = (battle.units[uid] for uid in battle.turn_order_unit_ids)
        summon = MedusaSummon(first.player_id)
        battle.summon_unit(summon, Position(4, 4), summoner=first)
        battle.transfer_unit_control(summon, second)
        battle.end_turn()
        state = battle_state_for_viewer(battle, second.player_id, second.owner_seat_id)
        self.assertEqual(state["control_handoff_unit_id"], summon.unit_id)
        self.assertEqual(state["turn_preview"][0], dict(kind="hero", unit_id=summon.unit_id,
                                                        team_id=second.player_id, seat_id=second.owner_seat_id,
                                                        extra=False))
        self.assertEqual(state["turn_preview"][1]["unit_id"], second.unit_id)

    def test_extra_turn_army_and_end_limit(self):
        battle = create_battle(["ellie", "strategy_infantry"], ["bard"])
        first, second = battle.turn_order_unit_ids[:2]
        battle._pending_exclusive_turn_unit_id = first
        battle.turn_timeout_limit = battle.completed_turns + 4
        turns = battle_state_for_viewer(battle, None)["turn_preview"]
        self.assertEqual([(item["unit_id"], item["extra"]) for item in turns],
                         [(first, False), (first, True), (second, False), (None, False)])
        self.assertEqual(turns[-1], dict(kind="army", unit_id=None, team_id=1, seat_id=None, extra=False))
        battle.winner = 1
        self.assertEqual(battle_state_for_viewer(battle, None)["turn_preview"], [])
