"""Roster-wide opening, ownership and recall checks for implemented knights."""

import unittest

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import (
    RoomBattleEntry, create_hero, create_room_battle, list_heroes,
)
from wujiang.tactical.rooms.autochess import _footprint


# The activation skill is not always the first skill in the kit.
MOUNT_SKILLS = {
    "masamune": "motor_horse",
    "dragon_rider": "summon_dragon",
    "excel_r032": "summon_great_unicorn",
    "excel_r102": "zombie_horse",
    "excel_r111": "red_dragon_summon",
    "excel_r129": "street_motorcycle_summon",
    "excel_r149": "lava_dragon_eagle",
    "excel_r177": "dark_steed",
    "excel_r200": "proud_steel_horse",
    "excel_r213": "yasha_four_leg_ship",
    "excel_r236": "giant_rock_horse",
    "excel_r253": "mechanical_horse",
    "excel_r261": "iron_horse",
    "excel_r271": "royal_horse",
    "excel_r318": "aaron_electronic_horse",
    "excel_r323": "wyvern",
}
NO_OPENING_MOUNT = {"excel_r223", "excel_r230", "excel_r243"}


class KnightMountRules(unittest.TestCase):
    def test_all_public_knights_have_an_explicit_opening(self):
        knights = {row["code"] for row in list_heroes() if row["role"] == "骑士"}
        self.assertEqual(knights, set(MOUNT_SKILLS) | NO_OPENING_MOUNT)
        for code in sorted(knights):
            with self.subTest(code=code):
                battle = create_room_battle(
                    [RoomBattleEntry("bard", 1, 1), RoomBattleEntry(code, 1, 3)],
                    [RoomBattleEntry(code, 2, 2)], mode="bp", board_width=16, board_height=12)
                riders = [unit for unit in battle.all_units() if unit.hero_code == code]
                self.assertEqual(len(riders), 2)
                for rider in riders:
                    mount = battle.mounted_unit_for(rider)
                    if code in NO_OPENING_MOUNT:
                        self.assertIsNone(mount)
                        continue
                    self.assertIsNotNone(mount)
                    self.assertIs(battle.rider_for(mount), rider)
                    self.assertIs(battle.effect_recipient(rider), mount)
                    self.assertEqual((mount.mount_owner_id, mount.summoner_id),
                                     (rider.unit_id, rider.unit_id))
                    cells = set(battle.unit_cells(mount))
                    self.assertEqual(cells, {rider.position.offset(dx, dy) for dx, dy in _footprint(code)})
                    self.assertTrue(all(battle.in_bounds(cell) for cell in cells))
                    for unit in battle.all_units():
                        if unit not in (rider, mount):
                            self.assertTrue(cells.isdisjoint(battle.unit_cells(unit)))
                    skill = rider.get_skill(MOUNT_SKILLS[code])
                    self.assertEqual(skill.uses_this_battle, 0)
                    self.assertFalse(skill.can_use(battle, rider)[0])

    def arena(self, code):
        battle = Battle(width=14, height=14)
        rider = create_hero(code, 1)
        enemy = create_hero("bard", 2)
        battle.add_unit(rider, Position(4, 4))
        battle.add_unit(enemy, Position(12, 12))
        battle.configure_turn_order([rider.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, rider, battle.mounted_unit_for(rider), rider.get_skill(MOUNT_SKILLS[code])

    def test_living_mount_still_counts_after_dismount_control_change_or_banishment(self):
        for code in MOUNT_SKILLS:
            with self.subTest(code=code):
                battle, rider, mount, skill = self.arena(code)
                rider.position = Position(8, 4)
                battle.sync_mounts_after_landing(rider)
                self.assertIsNone(battle.mounted_unit_for(rider))
                self.assertFalse(skill.can_use(battle, rider)[0])
                mount.player_id = 2
                self.assertFalse(skill.can_use(battle, rider)[0])
                mount.player_id = 1
                mount.banished = True
                self.assertFalse(skill.can_use(battle, rider)[0])
                self.assertEqual(skill.ai_payload_candidates(battle, rider, {}), [])
                self.assertEqual(skill.preview(battle, rider)["cells"], [])
                # A declaration made before a board change cannot create a duplicate.
                skill.execute(battle, rider, rider.position.to_dict())
                self.assertEqual([u for u in battle.all_units() if u.hero_code == mount.hero_code],
                                 [mount])

    def test_ally_turn_does_not_count_towards_the_wait(self):
        for code in MOUNT_SKILLS:
            with self.subTest(code=code):
                battle, rider, mount, skill = self.arena(code)
                ally = create_hero("elite_soldier", rider.player_id)
                battle.add_unit(ally, Position(1, 12))
                battle.configure_turn_order([ally.unit_id, rider.unit_id, battle.hero_units(2)[0].unit_id])
                battle.start_current_turn()
                self.assertIs(battle.current_turn_unit(), ally)
                mount.alive = False
                battle.cleanup_dead_units()
                self.advance(battle)
                self.assertIs(battle.current_turn_unit(), rider)
                self.assertFalse(skill.can_use(battle, rider)[0])
                for _ in range(3):
                    self.advance(battle)
                self.assertIs(battle.current_turn_unit(), rider)
                ok, reason = skill.can_use(battle, rider)
                self.assertTrue(ok, reason)

    @staticmethod
    def advance(battle):
        prompt = battle.pending_damage_choice
        if prompt is not None:
            battle.perform_action({"type": "damage_choice", "unit_id": prompt["unit_id"],
                                   "target_unit_id": "decline"})
        battle.perform_action({"type": "end_turn"})

    def test_one_complete_owner_turn_then_one_legal_recall(self):
        for code in MOUNT_SKILLS:
            with self.subTest(code=code):
                battle, rider, mount, skill = self.arena(code)
                if code in ("excel_r200", "excel_r261"):
                    self.assert_shorthand_mount(battle, mount)
                mount.alive = False
                battle.cleanup_dead_units()
                self.assertIsNone(battle.mounted_unit_for(rider))
                for elapsed in range(4):
                    if elapsed in (0, 2):
                        self.assertIs(battle.current_turn_unit(), rider)
                        self.assertFalse(skill.can_use(battle, rider)[0])
                    self.advance(battle)
                self.assertIs(battle.current_turn_unit(), rider)
                ok, reason = skill.can_use(battle, rider)
                self.assertTrue(ok, reason)
                choices = skill.ai_payload_candidates(battle, rider, {})
                self.assertTrue(choices)
                battle.perform_action(choices[0])
                replacement, = [u for u in battle.all_units() if u.hero_code == mount.hero_code]
                self.assertIsNot(replacement, mount)
                self.assertEqual(replacement.mount_owner_id, rider.unit_id)
                if code in ("excel_r200", "excel_r261"):
                    self.assert_shorthand_mount(battle, replacement)
                if code != "excel_r236":  # Giant horse is recalled beside the rider.
                    self.assertIs(battle.mounted_unit_for(rider), replacement)
                self.assertFalse(skill.can_use(battle, rider)[0])
                skill.execute(battle, rider, choices[0])
                self.assertEqual([u for u in battle.all_units() if u.hero_code == mount.hero_code],
                                 [replacement])

    def assert_shorthand_mount(self, battle, horse):
        self.assertEqual((horse.stat("attack"), horse.stat("attack_range"), horse.stat("mana")), (0, 0, 0))
        panel = horse.to_public_dict(battle)["stats"]
        self.assertEqual((panel["attack"], panel["attack_range"]), (0, 0))
