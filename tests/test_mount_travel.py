"""Mount travel through the same previews, payloads and turn slots as play."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.flying_dragon_ship import FlyingDragonShip
from wujiang.tactical.heroes.proud_knight import HolyWarhorse
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.special_force_aaron import AaronElectronicHorse
from wujiang.tactical.rooms.ai import build_move_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _move_payload as simple_move
from wujiang.tactical.rooms.tendency.decide import _move as tendency_move


class MountTravelTests(unittest.TestCase):
    @staticmethod
    def board(*entries):
        battle = Battle(width=10, height=10)
        for unit, x, y in entries:
            battle.add_unit(unit, Position(x, y))
        battle.configure_turn_order([unit.unit_id for unit, _, _ in entries if not unit.is_summon])
        battle.start_battle()
        return battle

    def knight_board(self):
        owner = create_hero("excel_r102", 1)
        ally = create_hero("bard", 1)
        enemy = create_hero("elite_soldier", 2)
        battle = self.board((owner, 4, 4), (ally, 3, 5), (enemy, 8, 8))
        horse = battle.mounted_unit_for(owner)
        self.assertEqual(horse.hero_code, "corpse_zombie_horse")
        return battle, owner, ally, horse

    def advance(self, battle, actor):
        for _ in range(4):
            battle.perform_action({"type": "end_turn"})
            if battle.current_turn_unit() is actor:
                return
        self.fail("Expected the next turn of " + actor.name)

    def walk(self, battle, actor, x, y):
        cell = {"x": x, "y": y}
        snapshot = battle.action_snapshot_for(actor)
        self.assertTrue(snapshot["can_move"])
        self.assertIn(cell, snapshot["move_targets"])
        battle.perform_action({"type": "move", "unit_id": actor.unit_id, "path": [cell], **cell})
        self.assertIsNone(battle.pending_chain)
        self.assertEqual(actor.position, Position(x, y))

    @staticmethod
    def candidates(battle, actor):
        move = next(a for a in battle.action_snapshot_for(actor)["actions"] if a["kind"] == "move")
        rows = build_move_candidates(battle, actor, move, difficulty_profile("standard"))
        return {(row.payload["x"], row.payload["y"]): row.payload for row in rows}

    def test_zombie_horse_preserves_rear_offset_until_owner_walks_off_and_reboards(self):
        battle, rider, _, horse = self.knight_board()
        self.walk(battle, rider, 4, 5)
        self.assertIs(battle.mounted_unit_for(rider), horse)
        battle.perform_action(self.candidates(battle, horse)[4, 3])
        self.assertEqual((horse.position, rider.position), (Position(4, 3), Position(4, 4)))
        self.assertEqual((rider.normal_move_actions_used, rider.normal_move_steps_used), (1, 1))
        self.advance(battle, rider)
        self.walk(battle, rider, 5, 4)
        self.assertIsNone(horse.ridden_by_unit_id)
        self.assertIs(battle.effect_recipient(rider), rider)
        self.walk(battle, horse, 4, 2)
        self.assertEqual(rider.position, Position(5, 4))
        self.advance(battle, rider)
        self.walk(battle, rider, 4, 3)
        self.assertIs(battle.effect_recipient(rider), horse)
        self.assertIs(battle.rider_for(horse), rider)

    def test_occupied_single_seat_cannot_be_reclaimed_by_stepping_onto_empty_half(self):
        battle, owner, ally, horse = self.knight_board()
        self.walk(battle, owner, 5, 4)
        self.advance(battle, ally)
        battle.perform_action(self.candidates(battle, ally)[4, 5])
        self.assertIs(battle.mounted_unit_for(ally), horse)
        self.advance(battle, owner)
        self.assertNotIn((4, 4), self.candidates(battle, owner))
        self.assertNotIn({"x": 4, "y": 4}, battle.action_snapshot_for(owner)["move_targets"])
        with self.assertRaises(ActionError):
            battle.perform_action({"type": "move", "unit_id": owner.unit_id, "x": 4, "y": 4})
        self.assertIs(battle.rider_for(horse), ally)
        self.assertIsNone(battle.mounted_unit_for(owner))
        self.walk(battle, horse, 4, 3)
        self.assertEqual((ally.position, owner.position), (Position(4, 4), Position(5, 4)))

    def test_rider_walks_away_during_banish_and_is_not_dragged_after_return(self):
        battle, rider, _, horse = self.knight_board()
        battle.banish_unit(horse, 1)
        self.assertTrue(horse.banished)
        self.walk(battle, rider, 5, 4)
        self.advance(battle, rider)
        self.assertFalse(horse.banished)
        self.assertEqual(horse.position, Position(4, 4))
        self.walk(battle, horse, 4, 3)
        self.assertEqual(rider.position, Position(5, 4))
        self.assertIsNone(rider.mounted_on_unit_id)
        self.assertIsNone(horse.ridden_by_unit_id)
        self.assertIs(battle.effect_recipient(rider), rider)

    def test_banished_rider_is_not_reattached_to_a_horse_that_walked_away(self):
        battle, rider, _, horse = self.knight_board()
        battle.banish_unit(rider, 1)
        self.assertTrue(rider.banished)
        self.walk(battle, horse, 5, 4)
        self.advance(battle, rider)
        self.assertFalse(rider.banished)
        self.assertEqual(rider.position, Position(4, 4))
        self.assertIsNone(rider.mounted_on_unit_id)
        self.assertIsNone(horse.ridden_by_unit_id)
        self.assertEqual(battle.riders_for(horse), [])
        self.walk(battle, horse, 6, 4)
        self.assertEqual(rider.position, Position(4, 4))

    def test_returning_rider_does_not_reclaim_an_occupied_single_seat(self):
        battle, rider, ally, horse = self.knight_board()
        battle.banish_unit(rider, 1)
        battle.move_unit(ally, Position(4, 5))
        self.assertIsNone(rider.mounted_on_unit_id)
        battle.schedule_respawn(rider)
        prompt = battle.current_respawn_prompt()
        self.assertIsNotNone(prompt)
        self.assertTrue(set(prompt.options).isdisjoint(battle.unit_cells(horse)))
        self.assertEqual(battle.riders_for(horse), [ally])

    def test_empty_horse_steps_under_an_ally_then_carries_them_by_the_same_offset(self):
        battle, owner, ally, horse = self.knight_board()
        self.walk(battle, owner, 5, 4)
        battle.perform_action(self.candidates(battle, horse)[3, 4])
        self.assertEqual(ally.position, Position(3, 5))
        self.assertIs(battle.mounted_unit_for(ally), horse)
        self.assertIs(battle.rider_for(horse), ally)
        self.advance(battle, owner)
        self.walk(battle, horse, 3, 3)
        self.assertEqual((ally.position, owner.position), (Position(3, 4), Position(5, 4)))

    def test_single_seat_move_cannot_choose_between_two_valid_riders(self):
        from wujiang.tactical.placement_queries import legal_placement_batch
        from wujiang.tactical.rooms.ai import ai_enemy_view

        battle, owner, ally, horse = self.knight_board()
        self.walk(battle, owner, 3, 4)
        self.assertIsNone(battle.rider_for(horse))
        self.assertEqual(ally.position, Position(3, 5))
        self.assertNotIn({"x": 3, "y": 4}, battle.action_snapshot_for(horse)["move_targets"])
        self.assertNotIn((3, 4), self.candidates(battle, horse))
        with ai_enemy_view(battle, 1):
            # A mask which sees only individual cells must defer to full placement.
            self.assertIsNone(legal_placement_batch(battle, horse, [Position(3, 4)]))
        with self.assertRaises(ActionError):
            battle.perform_action({"type": "move", "unit_id": horse.unit_id, "x": 3, "y": 4})
        self.assertEqual(horse.position, Position(4, 4))
        self.assertIsNone(battle.rider_for(horse))

    def test_pass_through_does_not_move_an_ally_or_charge_a_passenger(self):
        battle, owner, ally, horse = self.knight_board()
        self.walk(battle, owner, 5, 4)
        path = [Position(3, 4), Position(2, 4)]
        battle.perform_action({"type": "move", "unit_id": horse.unit_id,
                               "path": [p.to_dict() for p in path], **path[-1].to_dict()})
        self.assertEqual(horse.position, path[-1])
        self.assertEqual(ally.position, Position(3, 5))
        self.assertIsNone(battle.rider_for(horse))
        self.assertIsNone(ally.mounted_on_unit_id)
        self.assertEqual(ally.normal_move_steps_used, 0)

    def test_rideable_demon_steps_under_a_mage_but_not_other_allies(self):
        demon = create_hero("excel_r103", 1)
        mage = create_hero("excel_r033", 1)
        soldier = create_hero("elite_soldier", 1)
        battle = self.board((demon, 4, 4), (mage, 3, 5), (soldier, 6, 4),
                            (create_hero("elite_soldier", 2), 8, 8))
        self.assertFalse(demon.is_mount)
        self.assertNotIn({"x": 5, "y": 4}, battle.action_snapshot_for(demon)["move_targets"])
        self.walk(battle, demon, 3, 4)
        self.assertIs(battle.mounted_unit_for(mage), demon)
        self.assertEqual(battle.mounted_skill_effect_sources(mage, mage.get_skill("lao_wave_bullet")), [demon])
        self.advance(battle, demon)
        self.walk(battle, demon, 3, 3)
        self.assertEqual(mage.position, Position(3, 4))

    def test_one_square_horse_carries_without_spending_riders_move(self):
        rider = create_hero("bard", 1)
        horse = HolyWarhorse(1)
        horse.summoner_id = rider.unit_id
        battle = self.board((rider, 3, 4), (create_hero("elite_soldier", 2), 6, 4), (horse, 4, 4))
        battle.perform_action(self.candidates(battle, rider)[4, 4])
        self.assertIs(battle.rider_for(horse), rider)
        self.advance(battle, rider)
        self.walk(battle, horse, 4, 3)
        self.assertEqual(rider.position, horse.position)
        self.assertEqual((rider.normal_move_actions_used, rider.normal_move_steps_used), (0, 0))
        self.walk(battle, rider, 3, 3)
        self.assertIsNone(battle.rider_for(horse))
        self.assertIsNone(battle.mounted_unit_for(rider))

    def test_ship_keeps_independent_passenger_offsets_and_one_can_leave(self):
        captain, ally = create_hero("bard", 1), create_hero("elite_soldier", 1)
        ship = FlyingDragonShip(1)
        ship.summoner_id = captain.unit_id
        battle = self.board((captain, 3, 4), (ally, 6, 5), (create_hero("bard", 2), 8, 8), (ship, 4, 4))
        self.walk(battle, captain, 4, 4)
        self.advance(battle, ally)
        self.assertNotIn(captain.position.to_dict(), battle.action_snapshot_for(ally)["move_targets"])
        self.walk(battle, ally, 5, 5)
        self.assertCountEqual(battle.riders_for(ship), [captain, ally])
        self.advance(battle, captain)
        battle.perform_action(self.candidates(battle, ship)[4, 3])
        self.assertEqual((captain.position, ally.position), (Position(4, 3), Position(5, 4)))
        self.walk(battle, captain, 3, 3)
        self.assertIsNone(captain.mounted_on_unit_id)
        self.assertEqual(ship.ridden_by_unit_id, ally.unit_id)
        self.assertEqual(battle.riders_for(ship), [ally])
        self.assertIs(battle.effect_recipient(ally), ship)

    def test_empty_ship_picks_up_two_allies_on_distinct_cells(self):
        captain, ally = create_hero("bard", 1), create_hero("elite_soldier", 1)
        ship = FlyingDragonShip(1)
        ship.summoner_id = captain.unit_id
        battle = self.board((captain, 3, 4), (ally, 3, 6), (create_hero("bard", 2), 8, 8), (ship, 4, 4))
        self.advance(battle, captain)
        self.walk(battle, ship, 3, 4)
        self.assertCountEqual(battle.riders_for(ship), [captain, ally])
        self.advance(battle, captain)
        self.walk(battle, ship, 4, 4)
        self.assertEqual((captain.position, ally.position), (Position(4, 4), Position(4, 6)))

    def test_ship_cannot_pick_up_an_ally_into_an_already_occupied_moving_seat(self):
        captain, ally = create_hero("bard", 1), create_hero("elite_soldier", 1)
        ship = FlyingDragonShip(1)
        ship.summoner_id = captain.unit_id
        battle = self.board((captain, 4, 3), (ally, 3, 4), (create_hero("bard", 2), 8, 8), (ship, 4, 4))
        self.walk(battle, captain, 4, 4)
        self.advance(battle, captain)
        self.assertNotIn({"x": 3, "y": 4}, battle.action_snapshot_for(ship)["move_targets"])
        with self.assertRaises(ActionError):
            battle.move_unit(ship, Position(3, 4))
        self.assertEqual(battle.riders_for(ship), [captain])
        self.assertEqual((captain.position, ally.position), (Position(4, 4), Position(3, 4)))

    def test_enemy_and_owner_only_mounts_stay_unavailable(self):
        for horse in (HolyWarhorse(2), AaronElectronicHorse(1)):
            with self.subTest(mount=horse.hero_code):
                rider = create_hero("bard", 1)
                battle = self.board((rider, 3, 4), (create_hero("elite_soldier", 2), 8, 8), (horse, 4, 4))
                self.assertNotIn(horse.position.to_dict(), battle.action_snapshot_for(rider)["move_targets"])
                self.assertNotIn((4, 4), self.candidates(battle, rider))
                with self.assertRaises(ActionError):
                    battle.perform_action({"type": "move", "unit_id": rider.unit_id, "x": 4, "y": 4})
                self.assertIsNone(battle.rider_for(horse))

    def test_lightweight_ai_walks_off_through_the_normal_action(self):
        for route in (simple_move, tendency_move):
            with self.subTest(route=route.__module__):
                battle, rider, _, horse = self.knight_board()
                snapshot = battle.action_snapshot_for(rider)
                args = {} if route is simple_move else {"away": False}
                move = route(battle, rider, snapshot, **args)
                self.assertIs(battle.mounted_unit_for(rider), horse)
                self.assertNotIn(Position(move["x"], move["y"]), battle.unit_cells(horse))
                battle.perform_action(move)
                self.assertIsNone(battle.mounted_unit_for(rider))
                self.assertIsNone(battle.rider_for(horse))
