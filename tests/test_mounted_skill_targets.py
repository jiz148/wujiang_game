"""Regression scenarios for target selection, pulls and a mount dying mid-hit."""
import unittest
from unittest.mock import patch

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.flying_dragon_ship import FlyingDragonShip
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.special_force_energy import add_energy
from wujiang.tactical.rooms.ai import skill_payloads_for_action


class MountedSkillTargets(unittest.TestCase):
    def duel(self, code, opponent="masamune", *, origin=2, target=5):
        battle = Battle(width=11, height=11)
        actor, rider = create_hero(code, 1), create_hero(opponent, 2)
        battle.add_unit(actor, Position(origin, 4))
        battle.add_unit(rider, Position(target, 4))
        battle.configure_turn_order([actor.unit_id, rider.unit_id])
        battle.start_battle()
        mount = battle.mounted_unit_for(rider)
        self.assertIsNotNone(mount)
        return battle, actor, rider, mount

    @staticmethod
    def line(battle, actor, target, code):
        skill = actor.get_skill(code)
        line = next(cells for cells in skill.patterns(battle, actor)
                    if target.position in cells and all(c.y == actor.position.y for c in cells))
        return {"type": "skill", "unit_id": actor.unit_id, "skill_code": code,
                "cells": [c.to_dict() for c in line]}

    @staticmethod
    def finish(battle):
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_kamui_yasha_snapshots_one_ship_from_both_directions(self):
        for origin in (1, 8):
            for hp in (0.25, 1.0):
                with self.subTest(origin=origin, hp=hp):
                    b, actor, rider, ship = self.duel("excel_r293", "excel_r213", origin=origin, target=4)
                    actor.mana_points, ship.current_hp = 1, hp
                    cell = rider.position
                    payload = self.line(b, actor, rider, "kamui_yasha")
                    self.assertEqual(b.build_queued_action(payload).target_unit_ids, [ship.unit_id])
                    b.perform_action(payload)
                    self.assertIn(rider.unit_id, b.pending_chain.pending_reactor_ids)
                    self.finish(b)
                    self.assertTrue(rider.alive)
                    self.assertEqual((rider.position, rider.current_hp), (cell, 1))
                    self.assertFalse(rider.has_status("夜叉封足"))
                    self.assertIsNone(b.winner)
                    if hp < 1:
                        self.assertFalse(ship.alive)
                        self.assertIsNone(b.mounted_unit_for(rider))
                        self.assertEqual(actor.mana_points, 2)
                    else:
                        self.assertIs(b.mounted_unit_for(rider), ship)
                        self.assertEqual(ship.current_hp, 0.5)
                        self.assertTrue(ship.has_status("夜叉封足"))
                        self.assertEqual(next(t for t in ship.traits if t.name == "船体叠修").pending, 1)

    def test_hook_and_chains_only_move_the_mount(self):
        for code, skill_code in (("excel_r309", "crocodile_hook_prey"),
                                 ("excel_r317", "crocodile_hook"), ("li", "chain_pull"),
                                 ("excel_r141", "feather_chain"), ("excel_r376", "chain_pull")):
            with self.subTest(skill=skill_code, hero=code):
                b, actor, rider, mount = self.duel(code)
                if code == "excel_r317":
                    add_energy(actor, 1)
                skill = actor.get_skill(skill_code)
                entry = b.skill_action_entry(actor, skill)
                self.assertEqual(entry["preview"]["target_unit_ids"], [mount.unit_id])
                if skill_code == "feather_chain":
                    payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": skill_code,
                               "target_unit_id": rider.unit_id}
                else:
                    payload = self.line(b, actor, rider, skill_code)
                self.assertEqual(b.build_queued_action(payload).target_unit_ids, [mount.unit_id])
                b.perform_action(payload)
                self.finish(b)
                self.assertIs(b.mounted_unit_for(rider), mount)
                self.assertEqual(rider.position, mount.position)
                self.assertEqual(b.distance_between_units(actor, mount), 1)
                self.assertEqual(rider.normal_move_steps_used, 0)
                self.assertEqual(rider.current_hp, 1)
                self.assertEqual(mount.current_hp, 0.5 if code == "excel_r309" else 1)

    def test_chain_moves_whole_ship_towards_right_and_keeps_passenger_offsets(self):
        b = Battle(width=11, height=11)
        actor, first, second = create_hero("li", 1), create_hero("bard", 2), create_hero("elite_soldier", 2)
        ship = FlyingDragonShip(2)
        ship.summoner_id = first.unit_id
        for unit, pos in ((actor, (8, 4)), (first, (2, 4)), (second, (5, 5)), (ship, (3, 4))):
            b.add_unit(unit, Position(*pos))
        b.configure_turn_order([actor.unit_id, first.unit_id, second.unit_id])
        b.start_battle()
        b.move_unit(first, Position(3, 4), via_skill=True, forced=True, max_distance=1)
        b.move_unit(second, Position(4, 5), via_skill=True, forced=True, max_distance=1)
        self.assertCountEqual(b.riders_for(ship), [first, second])
        b.perform_action(self.line(b, actor, first, "chain_pull"))
        self.finish(b)
        self.assertEqual((ship.position, first.position, second.position),
                         (Position(6, 4), Position(6, 4), Position(7, 5)))
        self.assertCountEqual(b.riders_for(ship), [first, second])

    def test_blocked_mount_cannot_be_abandoned_by_pull(self):
        b, actor, rider, horse = self.duel("li")
        b.blocked_cells.add((4, 5))  # Blocks only the back half of the horse.
        b.perform_action(self.line(b, actor, rider, "chain_pull"))
        self.finish(b)
        self.assertIs(b.mounted_unit_for(rider), horse)
        self.assertEqual((horse.position, rider.position), (Position(5, 4), Position(5, 4)))

    def test_direct_target_ai_old_click_and_status_share_recipient(self):
        b, actor, rider, ship = self.duel("excel_r382", "excel_r213")
        actor.current_mana = 4
        skill = actor.get_skill("silver_bullet")
        entry = b.skill_action_entry(actor, skill)
        self.assertEqual(entry["preview"]["target_unit_ids"], [ship.unit_id])
        candidates = skill_payloads_for_action(b, actor, entry)
        self.assertEqual([p["target_unit_id"] for p in candidates], [ship.unit_id])
        click = dict(candidates[0], target_unit_id=rider.unit_id, target_mounted_rider_directly=True)
        queued = b.build_queued_action(click)
        self.assertEqual(queued.payload["target_unit_id"], ship.unit_id)
        self.assertFalse(queued.payload["target_mounted_rider_directly"])
        b.perform_action(click)
        self.finish(b)
        self.assertTrue(ship.has_status("银质封技"))
        self.assertFalse(rider.has_status("银质封技"))

    def test_area_damage_and_debuff_are_not_duplicated(self):
        for hero, code in (("excel_r066", "black_cat_paw"), ("excel_r358", "ninja_explosive_shuriken"),
                           ("fire_funeral", "great_funeral")):
            with self.subTest(hero=hero):
                b, actor, rider, mount = self.duel(hero, target=3)
                before = (rider.current_hp, rider.current_mana, rider.stat("defense"))
                with patch.object(b, "resolve_damage", wraps=b.resolve_damage) as damage:
                    actor.get_skill(code).execute(b, actor, mount.position.to_dict())
                self.assertEqual([call.args[0].target for call in damage.call_args_list], [mount])
                self.assertEqual((rider.current_hp, rider.current_mana, rider.stat("defense")), before)

    def test_mana_can_choose_rider_without_automatic_shield_piercing(self):
        b, actor, rider, _ = self.duel("excel_r085", target=3)
        skill = actor.get_skill("thought_sketch")
        preview = b.skill_action_entry(actor, skill)["preview"]
        self.assertIn(rider.unit_id, preview["target_unit_ids"])
        self.assertTrue(b.skill_can_select_rider(actor, skill, rider))
        self.assertIn(rider.unit_id, preview["destinations_by_target"])
        payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": skill.code,
                   "target_unit_id": rider.unit_id, **preview["destinations_by_target"][rider.unit_id][0]}
        queued = b.build_queued_action(payload)
        self.assertEqual(queued.target_unit_ids, [rider.unit_id])
        self.assertNotIn(rider.unit_id, queued.payload.get("piercing_target_unit_ids", []))
