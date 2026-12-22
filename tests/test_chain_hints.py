"""Real response windows, including the repeated Blind Swordsman attack."""
from __future__ import annotations

import copy
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes import registry
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def opening(code="excel_r120", defender_code="excel_r207"):
    with patch.object(registry, "opening_player_for_units", return_value=1), patch.object(
            registry, "sort_units_for_classic", side_effect=list):
        battle = registry.create_battle(code, defender_code)
    source = battle.player_units(1)[0]
    defender = battle.player_units(2)[0]
    source.position, defender.position = Position(1, 1), Position(2, 1)
    return battle, source, defender


def options(battle):
    bundle = battle_state_for_viewer(battle, 2)["active_units"][0]
    return {item["action_code"]: item["preview"] for item in bundle["reactions"]["actions"]}


def respond(battle, unit, code, **params):
    battle.perform_action({"type": "chain_react", "unit_id": unit.unit_id, "action_code": code, **params})
    while battle.pending_chain is not None:
        battle.perform_action({"type": "chain_skip"})


class ChainHintTests(unittest.TestCase):
    def test_spear_hits_puppet_and_only_offers_rider_protection_when_hawk_is_also_hit(self):
        seat = registry.RoomBattleEntry
        for aligned in (True, False):
            with self.subTest(aligned=aligned), patch.object(registry, "opening_player_for_units", return_value=1), \
                    patch.object(registry, "sort_units_for_classic", side_effect=list):
                battle = registry.create_room_battle(
                    [seat("excel_r179", 1, 1), seat("excel_r300", 1, 1)],
                    [seat("excel_r307", 2, 2), seat("excel_r149", 2, 2)])
                spear = battle.current_turn_unit()
                puppet, rider, hawk = battle.player_units(2)
                spear.position = Position(2, 4)
                puppet.position = Position(3, 4)
                rider.position = hawk.position = Position(4, 4 if aligned else 5)
                battle.perform_action({"type": "attack", "unit_id": spear.unit_id, "cells": [puppet.position.to_dict()]})
                reactions = battle.pending_chain.options_by_unit
                self.assertIn(puppet.unit_id, reactions)
                self.assertEqual(rider.unit_id in reactions, aligned)
                if aligned:
                    preview = next(a.preview for a in reactions[rider.unit_id] if a.action_code == "protection")
                    self.assertEqual(preview["target_unit_ids"], [hawk.unit_id])

    def test_iro_pierces_dragon_ion_shield_and_mount_receives_rider_protection(self):
        for defender, code, pierce, damage in (("excel_r228", "ion_shield", "full", 1),
                                              ("excel_r149", "protection", "half", .25)):
            with self.subTest(defender=defender):
                battle, source, actor = opening("excel_r181", defender)
                target = battle.mounted_unit_for(actor) or actor
                target.position = actor.position
                battle.perform_action({"type":"attack", "unit_id":source.unit_id, "target_unit_id":target.unit_id})
                before = copy.deepcopy(battle.reaction_snapshot_for(actor))
                preview = options(battle)[code]
                self.assertEqual(preview["target_unit_ids"], [target.unit_id])
                risk = preview["shield_break"][target.unit_id]
                self.assertEqual((risk["pierce"], risk["damage"]), (pierce, damage))
                self.assertEqual(battle.reaction_snapshot_for(actor), before)
                payload = {"target_unit_ids":[actor.unit_id]} if preview["requires_target"] else {}
                respond(battle, actor, code, **payload)
                self.assertEqual(target.current_hp, 1 - damage)
                if code == "protection":
                    self.assertIsNot(target, actor)
                    self.assertEqual((actor.shields, target.shields), (0, 1))

    def test_lob_piercing_trait_visible_without_false_basic_attack_quote(self):
        battle, source, orca = opening("excel_r254", "excel_r185")
        source.position, orca.position = Position(1, 4), Position(6, 4)
        body = set(battle.unit_cells(orca))
        area = next(cells for cells in source.get_skill("shield_lob").patterns(battle, source) if body <= set(cells))
        battle.perform_action({"type":"skill", "unit_id":source.unit_id, "skill_code":"shield_lob",
                               "cells":[cell.to_dict() for cell in area]})
        visible = battle_state_for_viewer(battle, 2)["units"]
        public_source = next(unit for unit in visible if unit["id"] == source.unit_id)
        self.assertIn("所有伤害破魔", [trait["name"] for trait in public_source["traits"]])
        self.assertNotIn("shield_break", options(battle)["ion_shield"])
        # An explicit skill pierce declaration can surface a warning only.
        with patch.dict(battle.pending_chain.queued_action.payload, ignore_shield=True):
            self.assertEqual(options(battle)["ion_shield"]["shield_break"], {orca.unit_id:{"pierce":"full"}})
        respond(battle, orca, "ion_shield", target_unit_ids=[orca.unit_id])
        self.assertTrue(any(event.defense_reason == "shield_break" for event in battle.visual_events))
        self.assertEqual(orca.current_hp, 0)

    def test_two_full_evasions_and_third_attack_piercing_light_wall(self):
        battle, source, target = opening()
        attack = {"type": "attack", "unit_id": source.unit_id}
        battle.perform_action(attack)
        for x in (3, 4):
            prior = copy.deepcopy(battle.reaction_snapshot_for(target))
            rng = random.getstate()
            preview = options(battle)["evasion"]
            self.assertTrue(preview["resets_attack"])
            self.assertEqual(preview["outside_cells"], [{"x": x, "y": y} for y in range(3)])
            self.assertEqual(len(preview["cells"]), 7)
            self.assertEqual(prior, battle.reaction_snapshot_for(target))
            self.assertEqual(rng, random.getstate())
            respond(battle, target, "evasion", x=x, y=1)
            self.assertEqual(target.current_hp, 1)
            self.assertEqual(source.attacks_used, 0)
            self.assertFalse(any("但没有位移" in line for line in battle.logs))
            battle.perform_action({"type": "move", "unit_id": source.unit_id, "x": x - 1, "y": 1})
            battle.perform_action(attack)
        choices = options(battle)
        self.assertNotIn("evasion", choices)
        self.assertEqual(choices["light_wall"]["shield_break"][target.unit_id],
                         {"pierce": "full", "power": 6, "defense": 3, "damage": 1})
        respond(battle, target, "light_wall", target_unit_ids=[target.unit_id])
        events = battle_state_for_viewer(battle, 2)["visual_events"]
        self.assertEqual(events[-1]["defense_reason"], "shield_break")
        self.assertNotIn("_resolution_token", events[-2]["metadata"])
        self.assertEqual(events[-2]["metadata"]["hits"], [{
            "target_id": target.unit_id, "attack": 6, "defense": 3, "base": 1, "actual": 1, "blocked": False,
        }])
        self.assertEqual(target.current_hp, 0)

    def test_inside_is_legal_but_hit_and_no_reset(self):
        battle, source, target = opening()
        battle.perform_action({"type": "attack", "unit_id": source.unit_id})
        preview = options(battle)["evasion"]
        self.assertIn({"x": 2, "y": 2}, preview["cells"])
        self.assertNotIn({"x": 2, "y": 2}, preview["outside_cells"])
        respond(battle, target, "evasion", x=2, y=2)
        self.assertEqual(source.attacks_used, 1)
        self.assertEqual(target.current_hp, 0)

    def test_large_footprint_must_entirely_leave_the_area(self):
        battle, source, target = opening()
        target.footprint_offsets = [(0, 0), (-1, 0)]
        source.position = Position(1, 2)
        battle.perform_action({"type": "attack", "unit_id": source.unit_id})
        preview = options(battle)["evasion"]
        self.assertIn({"x": 3, "y": 1}, preview["cells"])
        self.assertNotIn({"x": 3, "y": 1}, preview["outside_cells"])
        self.assertIn({"x": 3, "y": 0}, preview["outside_cells"])

    def test_declared_cell_and_geometry_only_skill(self):
        battle, source, target = opening("ellie")
        battle.perform_action({"type": "skill", "skill_code": "curse", "unit_id": source.unit_id,
                               "target_unit_id": target.unit_id})
        preview = options(battle)["evasion"]
        self.assertEqual(preview["outside_cells"], preview["cells"])
        self.assertFalse(preview["resets_attack"])
        battle.pending_chain.queued_action.payload["target_cells_are_geometry_only"] = True
        self.assertNotIn("outside_cells", options(battle)["evasion"])

    def test_light_wall_vs_ordinary_and_half_piercing_attack(self):
        for hero, reason, loss in (("ellie", "shield", 0), ("undead_king_lina", "shield_half_break", 0.5)):
            with self.subTest(hero=hero):
                battle, source, target = opening(hero)
                if hero == "undead_king_lina":
                    target.position = Position(4, 1)
                source.base_stats.attack, target.base_stats.defense = 5, 4
                battle.perform_action({"type": "attack", "unit_id": source.unit_id, "target_unit_id": target.unit_id})
                preview = options(battle)["light_wall"]
                if loss:
                    self.assertEqual(preview["shield_break"][target.unit_id],
                                     {"pierce": "half", "power": 4, "defense": 4, "damage": loss})
                else:
                    self.assertNotIn("shield_break", preview)
                respond(battle, target, "light_wall", target_unit_ids=[target.unit_id])
                self.assertTrue(any(e.defense_reason == reason for e in battle.visual_events))
                self.assertEqual(target.current_hp, 1 - loss)
                # An unrelated follow-up must not be read as damage from the original hit.
                event = next(e for e in battle.visual_events if e.action_type == "attack")
                self.assertEqual(sum(hit["actual"] for hit in event.metadata.get("hits", [])), loss)
                with patch("wujiang.tactical.rooms.multiplayer.hidden_unit_ids_for_viewer", return_value={target.unit_id}):
                    events = battle_state_for_viewer(battle, 1)["visual_events"]
                self.assertFalse(any(e["metadata"].get("hits") for e in events))
