"""R281 forms, defense, division and singularity acceptance scenarios."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.registry import RoomBattleEntry, create_battle, create_hero, create_room_battle, list_heroes
from wujiang.tactical.heroes.ai_policy import object_owned_optional_choice, optional_choice_actor
from wujiang.tactical.rooms.ai import build_reaction_candidates, build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.multiplayer import GameRoom, RoomError, battle_state_for_viewer
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_chain_reaction as simple_reaction
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_chain_reaction as tendency_reaction


class R281ConfirmedRules(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r281", "elite_soldier"], ["elite_soldier"])
        actor = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r281")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = Position(3, 3), Position(4, 3), Position(8, 3)
        actor.max_health = actor.current_hp = 20
        battle.configure_turn_order([actor.unit_id, enemy.unit_id, ally.unit_id])
        battle.start_current_turn()
        return battle, actor, ally, enemy

    @staticmethod
    def cast_human(battle, actor):
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "mercury_human_form"})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})

    def test_exact_partial_kit_hidden_and_human_skills(self):
        actor = create_hero("excel_r281", 1)
        self.assertEqual({"mercury_human_form", "mercury_frog_form", "mercury_metal_form",
                          "mercury_singularity", "mercury_defense"},
                         {skill.code for skill in actor.skills})
        self.assertEqual({"水银形态互斥", "水银分裂", "水银免友伤"},
                         {trait.name for trait in actor.traits})
        self.assertTrue(any(entry["code"] == "excel_r281" for entry in list_heroes()))
        battle, actor, _, _ = self.board()
        self.cast_human(battle, actor)
        self.assertEqual({"shensu", "fly_leap", "chain_pull", "pierce", "protection"},
                         set(actor.skill_map()) - {"mercury_human_form", "mercury_frog_form",
                                                   "mercury_metal_form", "mercury_singularity",
                                                   "mercury_defense"})
        self.assertEqual(1.5, actor.get_skill("pierce").mana_cost_for_payload(battle, actor, {}))

    def test_granted_skill_is_formally_usable_and_shares_player_list(self):
        battle, actor, _, _ = self.board()
        self.cast_human(battle, actor)
        action_codes = {item.get("code") for item in battle.action_snapshot_for(actor)["actions"]}
        self.assertTrue({"shensu", "fly_leap", "chain_pull", "pierce", "protection"}
                        .issubset(action_codes))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "shensu"})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertEqual(1, actor.get_skill("shensu").uses_this_battle)
        self.assertTrue(actor.has_status("神速"))

    def test_human_form_toggle_retains_granted_skill_history(self):
        battle, actor, _, _ = self.board()
        self.cast_human(battle, actor)
        pierce = actor.get_skill("pierce")
        pierce.uses_this_battle = 1
        self.assertFalse(actor.get_skill("mercury_human_form").can_use(battle, actor)[0])
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
        self.cast_human(battle, actor)
        self.assertNotIn("pierce", actor.skill_map())
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
        self.cast_human(battle, actor)
        self.assertIs(actor.get_skill("pierce"), pierce)
        self.assertEqual(1, pierce.uses_this_battle)

    def test_metal_form_uses_latest_source_and_excludes_other_forms(self):
        battle, actor, _, _ = self.board()
        self.assertEqual((4, 4, 2), (actor.stat("attack"), actor.stat("defense"), actor.stat("speed")))
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "mercury_metal_form"})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertEqual((5, 7, 1), (actor.stat("attack"), actor.stat("defense"), actor.stat("speed")))
        self.assertFalse(actor.get_skill("mercury_human_form").can_use(battle, actor)[0])
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "mercury_human_form"})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertEqual((4, 4, 2), (actor.stat("attack"), actor.stat("defense"), actor.stat("speed")))
        self.assertFalse(actor.has_status("金属形态"))
        self.assertTrue(actor.has_status("人形"))

    def test_metal_form_player_and_three_ai_routes(self):
        battle, actor, _, enemy = self.board()
        enemy.position = Position(5, 3)
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "mercury_metal_form")
        self.assertEqual([actor.unit_id], action["preview"]["target_unit_ids"])
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(actor.get_skill("mercury_metal_form").can_use(battle, actor, payload)[0])

    def test_friendly_damage_immunity_and_enemy_damage(self):
        battle, actor, ally, enemy = self.board()
        battle.resolve_damage(DamageContext(source=ally, target=actor,
                                            raw_damage=3, attack_power=0,
                                            is_skill=True, action_name="友伤检验"))
        self.assertEqual(20, actor.current_hp)
        battle.resolve_damage(DamageContext(source=actor, target=actor,
                                            raw_damage=2, attack_power=0,
                                            is_skill=True, action_name="自伤检验"))
        self.assertEqual(20, actor.current_hp)
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            raw_damage=3, attack_power=0,
                                            is_skill=True, action_name="敌伤检验"))
        self.assertEqual(17, actor.current_hp)
        battle.resolve_damage(DamageContext(source=None, target=actor,
                                            raw_damage=2, attack_power=0,
                                            is_skill=True, action_name="天气检验"))
        self.assertEqual(15, actor.current_hp)

    def test_player_preview_and_three_ai_routes(self):
        battle, actor, _, _ = self.board()
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "mercury_human_form")
        self.assertEqual([actor.unit_id], action["preview"]["target_unit_ids"])
        self.assertFalse(action["preview"]["requires_target"])
        skill = actor.get_skill("mercury_human_form")
        candidates = build_skill_candidates(battle, actor, action,
                                            difficulty_profile("standard"), instant_only=False)
        self.assertTrue(candidates)
        for payload in (max(candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, action),
                        tendency_skill(battle, actor, action)):
            self.assertIsNotNone(payload)
            self.assertEqual("mercury_human_form", payload["skill_code"])
            self.assertTrue(skill.can_use(battle, actor, payload)[0])

    def test_frog_leap_moves_then_attacks_area_with_chain(self):
        battle, actor, ally, enemy = self.board()
        actor.current_mana = 2
        ally.max_health = ally.current_hp = 10
        enemy.max_health = enemy.current_hp = 10
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "mercury_frog_form"})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertEqual(1, actor.stat("speed"))
        self.assertEqual(0, actor.get_skill("mercury_frog_leap").mana_cost)
        self.assertNotIn("fly_leap", actor.skill_map())
        self.assertFalse(actor.get_skill("mercury_human_form").can_use(battle, actor)[0])
        preview = actor.get_skill("mercury_frog_leap").preview(battle, actor)
        self.assertIn({"x": 6, "y": 3}, preview["cells"])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "mercury_frog_leap",
                               "x": 6, "y": 3})
        for _ in range(20):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        self.assertIsNone(battle.pending_chain)
        self.assertEqual(Position(6, 3), actor.position)
        self.assertEqual(2, actor.current_mana)
        self.assertLess(enemy.current_hp, 10)
        self.assertLess(ally.current_hp, 10)
        self.assertEqual(20, actor.current_hp)
        self.assertTrue(any("等待玩家 2 的连锁响应" in line for line in battle.logs))

    def test_frog_and_human_forms_replace_each_other_and_keep_leap_history(self):
        battle, actor, _, _ = self.board()
        self.cast_human(battle, actor)
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "mercury_frog_form"})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertNotIn("fly_leap", actor.skill_map())
        frog_leap = actor.get_skill("mercury_frog_leap")
        frog_leap.uses_this_battle = 1
        for _ in range(3):
            battle.perform_action({"type": "end_turn"})
        self.cast_human(battle, actor)
        self.assertNotIn("mercury_frog_leap", actor.skill_map())
        self.assertIn("fly_leap", actor.skill_map())
        self.assertIs(next(trait for trait in actor.traits if trait.name == "水银形态互斥")
                      .frog_skills[0], frog_leap)
        self.assertEqual(1, frog_leap.uses_this_battle)

    def test_frog_landing_is_basic_attack_not_magic_damage(self):
        for immunity, should_damage in (("magic_immunity", True),
                                        ("physical_immunity", False)):
            with self.subTest(immunity=immunity):
                battle, actor, ally, enemy = self.board()
                ally.position = Position(1, 1)
                enemy.max_health = enemy.current_hp = 10
                setattr(enemy, immunity, True)
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": "mercury_frog_form"})
                while battle.pending_chain is not None:
                    battle.perform_action({"type": "chain_skip"})
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": "mercury_frog_leap", "x": 6, "y": 3})
                for _ in range(20):
                    if battle.pending_chain is None:
                        break
                    battle.perform_action({"type": "chain_skip"})
                self.assertEqual(should_damage, enemy.current_hp < 10)
                self.assertEqual(0, actor.attacks_used)

    def test_frog_form_and_landing_ai_routes(self):
        battle, actor, ally, _ = self.board()
        ally.position = Position(1, 1)
        form_action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                           if item.get("code") == "mercury_frog_form")
        form_skill = actor.get_skill("mercury_frog_form")
        form_candidates = build_skill_candidates(
            battle, actor, form_action, difficulty_profile("standard"), instant_only=False)
        self.assertTrue(form_candidates)
        for payload in (max(form_candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, form_action),
                        tendency_skill(battle, actor, form_action)):
            self.assertIsNotNone(payload)
            self.assertTrue(form_skill.can_use(battle, actor, payload)[0])
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": "mercury_frog_form"})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        leap = actor.get_skill("mercury_frog_leap")
        leap_action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                           if item.get("code") == leap.code)
        candidates = build_skill_candidates(
            battle, actor, leap_action, difficulty_profile("standard"), instant_only=False)
        self.assertTrue(candidates)
        for payload in (max(candidates, key=lambda item: item.score).payload,
                        simple_skill(battle, actor, leap_action),
                        tendency_skill(battle, actor, leap_action)):
            self.assertIsNotNone(payload)
            self.assertTrue(leap.can_use(battle, actor, payload)[0])
            self.assertGreater(leap.ai_payload_value(battle, actor, payload), 0)

    def test_destruction_splits_into_independent_decremented_heroes(self):
        battle, actor, ally, enemy = self.board()
        actor.current_hp = 0.1
        origin = actor.position
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            raw_damage=1, attack_power=0,
                                            is_skill=True, action_name="分裂检验"))
        descendants = [unit for unit in battle.player_units(1)
                       if unit.hero_code == "excel_r281" and unit.alive]
        self.assertEqual(len(descendants), 2)
        self.assertEqual({unit.unit_id for unit in descendants}.issubset(
                         set(battle.turn_order_unit_ids)), True)
        self.assertEqual(2, len({unit.unit_id for unit in descendants}))
        self.assertTrue(all(not unit.is_summon and not unit.is_clone
                            for unit in descendants))
        self.assertIn(origin, {unit.position for unit in descendants})
        self.assertTrue(all((unit.base_stats.attack, unit.base_stats.defense,
                             unit.base_stats.speed, unit.base_stats.attack_range,
                             unit.base_stats.mana) == (3, 3, 1, 1, 3)
                            for unit in descendants))
        self.assertTrue(all(unit.current_hp == unit.max_health
                            and unit.current_mana == 3 for unit in descendants))

    def test_all_one_body_does_not_split_again(self):
        battle, actor, ally, enemy = self.board()
        for stat in ("attack", "defense", "speed", "attack_range", "mana"):
            setattr(actor.base_stats, stat, 1)
        actor.current_hp = 0.1
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            raw_damage=1, attack_power=0,
                                            is_skill=True, action_name="终止检验"))
        self.assertFalse(any(unit.hero_code == "excel_r281"
                             for unit in battle.player_units(1)))

    def test_division_stops_when_next_generation_would_be_all_one(self):
        battle, actor, ally, enemy = self.board()
        for stat in ("attack", "defense", "speed", "attack_range", "mana"):
            setattr(actor.base_stats, stat, 2)
        actor.current_hp = 0.1
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            raw_damage=1, attack_power=0,
                                            is_skill=True, action_name="最低代检验"))
        self.assertFalse(any(unit.hero_code == "excel_r281"
                             for unit in battle.player_units(1)))

    def test_division_with_no_neighbor_keeps_one_new_body(self):
        battle, actor, ally, enemy = self.board()
        origin = actor.position
        occupied = {ally.position}
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if not (dx or dy):
                    continue
                cell = origin.offset(dx, dy)
                if cell in occupied:
                    continue
                blocker = create_hero("elite_soldier", 1)
                battle.add_unit(blocker, cell)
                occupied.add(cell)
        actor.current_hp = 0.1
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            raw_damage=1, attack_power=0,
                                            is_skill=True, action_name="无邻格分裂检验"))
        descendants = [unit for unit in battle.player_units(1)
                       if unit.hero_code == "excel_r281"]
        self.assertEqual(len(descendants), 1)
        self.assertEqual(descendants[0].position, origin)

    def test_split_bodies_each_receive_real_future_hero_turn(self):
        battle, actor, ally, enemy = self.board()
        battle.configure_turn_order([enemy.unit_id, actor.unit_id, ally.unit_id])
        battle.start_current_turn()
        actor.current_hp = 0.1
        battle.resolve_damage(DamageContext(source=enemy, target=actor,
                                            raw_damage=1, attack_power=0,
                                            is_skill=True, action_name="分裂轮槽检验"))
        descendants = [unit for unit in battle.player_units(1)
                       if unit.hero_code == "excel_r281"]
        self.assertEqual(len(descendants), 2)
        battle.perform_action({"type": "end_turn"})
        first = battle.current_turn_unit()
        self.assertIn(first, descendants)
        self.assertTrue(first.turn_ready)
        battle.perform_action({"type": "end_turn"})
        second = battle.current_turn_unit()
        self.assertIn(second, descendants)
        self.assertIsNot(second, first)
        self.assertTrue(second.turn_ready)

    def test_split_turn_slots_keep_opposing_hero_between_new_bodies(self):
        battle = create_battle(["excel_r281", "elite_soldier"],
                               ["elite_soldier", "elite_soldier"])
        actor = next(unit for unit in battle.player_units(1)
                     if unit.hero_code == "excel_r281")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemies = list(battle.player_units(2))
        actor.position, ally.position = Position(3, 3), Position(0, 0)
        enemies[0].position, enemies[1].position = Position(8, 3), Position(8, 5)
        battle.configure_turn_order([enemies[0].unit_id, actor.unit_id,
                                     enemies[1].unit_id, ally.unit_id])
        battle.start_current_turn()
        actor.current_hp = 0.1
        battle.resolve_damage(DamageContext(source=enemies[0], target=actor,
                                            raw_damage=1, attack_power=0,
                                            is_skill=True, action_name="交叉轮槽检验"))
        descendants = [unit for unit in battle.player_units(1)
                       if unit.hero_code == "excel_r281"]
        order = battle.turn_order_unit_ids
        positions = sorted(order.index(unit.unit_id) for unit in descendants)
        self.assertEqual(positions, [1, 3])
        self.assertEqual(order[2], enemies[1].unit_id)

    def test_player_chooses_second_body_landing_after_lethal_hit(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units",
                        return_value=2):
            battle = create_battle(["excel_r281"], ["excel_r289"])
        actor = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        actor.position, enemy.position = Position(4, 3), Position(5, 3)
        actor.current_hp = 0.1
        enemy.current_mana = 3
        battle.configure_turn_order([enemy.unit_id, actor.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "meteor_swallow",
                               "target_unit_id": actor.unit_id,
                               "choice_code": "paid"})
        for _ in range(12):
            if battle.pending_damage_choice is not None or battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt["kind"], "required_placement")
        chooser = optional_choice_actor(battle, prompt["unit_id"])
        self.assertIsNotNone(chooser)
        chosen = object_owned_optional_choice(battle, chooser, prompt)
        self.assertIn(chosen, prompt["options"])
        battle.perform_action({"type": "damage_choice", "unit_id": prompt["unit_id"],
                               "target_unit_id": chosen})
        descendants = [unit for unit in battle.player_units(1)
                       if unit.hero_code == "excel_r281"]
        self.assertEqual(len(descendants), 2)
        x, y = (int(part) for part in chosen.split(",", 1))
        self.assertIn(Position(x, y), {unit.position for unit in descendants})

    def test_room_owner_can_place_both_second_generation_splits_and_command_them(self):
        battle = create_room_battle([RoomBattleEntry("excel_r281", 1, 3)],
                                    [RoomBattleEntry("excel_r134", 2, 4)],
                                    board_width=10, board_height=10)
        mercury = next(iter(battle.hero_units(1)))
        enemy = next(iter(battle.hero_units(2)))
        mercury.position, enemy.position = Position(5, 8), Position(6, 9)
        battle.configure_turn_order([enemy.unit_id, mercury.unit_id])
        battle.start_current_turn()
        room = GameRoom("R281AB", seat_count=4)
        room.seats[2].team_id, room.seats[3].team_id = 2, 1
        room.battle, room.status = battle, "battle"
        owner = room.seats[3].claim("水银玩家")
        teammate = room.seats[1].claim("同队玩家")
        room.seats[4].claim("对方玩家")

        def pierce():
            battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                                   "skill_code": "large_pierce",
                                   "cells": [Position(5, y).to_dict() for y in (7, 8, 9)]})
            for _ in range(12):
                if battle.pending_damage_choice or not battle.pending_chain:
                    break
                battle.perform_action({"type": "chain_skip"})
            self.assertIsNotNone(battle.pending_damage_choice)

        def place(cell):
            prompt = battle.pending_damage_choice
            self.assertEqual(prompt["kind"], "required_placement")
            self.assertEqual(prompt["owner_seat_id"], 3)
            self.assertIs(room._current_prompt_seat(), room.seats[3])
            self.assertIn(cell, prompt["options"])
            choice = {"type": "damage_choice", "unit_id": prompt["unit_id"], "target_unit_id": cell}
            with self.assertRaises(RoomError):
                room.perform_action(teammate, choice)
            room.perform_action(owner, choice)
            return prompt["unit_id"]

        mercury.current_hp = 0.1
        pierce()
        place("5,9")
        children = battle.hero_units(1)
        self.assertEqual(len(children), 2)
        for child in children:
            child.current_hp = 0.1
        pierce()
        selected = {place("4,8"), place("4,9")}
        self.assertEqual(selected, {unit.unit_id for unit in children})
        self.assertIsNone(battle.pending_damage_choice)
        bodies = battle.hero_units(1)
        self.assertEqual(len(bodies), 4)
        self.assertTrue(all(battle.owner_seat_for(unit) == 3 for unit in bodies))
        battle.perform_action({"type": "end_turn"})
        active = battle.current_turn_unit()
        self.assertIn(active, bodies)
        view = battle_state_for_viewer(battle, 1, viewer_seat_id=3)
        self.assertEqual([unit["unit_id"] for unit in view["active_units"]], [active.unit_id])
        self.assertFalse(battle_state_for_viewer(battle, 1, viewer_seat_id=1)["active_units"])
        room.perform_action(owner, {"type": "skill", "unit_id": active.unit_id,
                                    "skill_code": "mercury_human_form"})
        self.assertIn("shensu", active.skill_map())
        room.set_ai_takeover(owner, True)
        self.assertTrue(all(room._actor_is_ai_controlled(unit) for unit in bodies))

    def test_singularity_requires_odd_multiple_and_replaces_all_old_bodies(self):
        battle, actor, ally, enemy = self.board()
        actor.owner_seat_id = 3
        from wujiang.tactical.heroes.mercury_hero_r281 import MercuryDivisionTrait

        extra = [MercuryDivisionTrait.successor(actor) for _ in range(2)]
        for child, cell in zip(extra, (Position(6, 3), Position(7, 3))):
            battle.summon_unit(child, cell)
        battle.replace_hero_turn_slots([actor.unit_id],
                                       [actor.unit_id, *(unit.unit_id for unit in extra)])
        skill = actor.get_skill("mercury_singularity")
        self.assertTrue(skill.can_use(battle, actor)[0])
        self.assertTrue(skill.preview(battle, actor)["choice_after_cast"])
        old_ids = {actor.unit_id, *(unit.unit_id for unit in extra)}
        for unit in (ally, enemy):
            unit.max_health = unit.current_hp = 20
        enemy.base_stats.defense = 5
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": skill.code})
        for _ in range(40):
            if battle.pending_damage_choice is not None:
                prompt = battle.pending_damage_choice
                choice = prompt["options"][0]
                battle.perform_action({"type": "damage_choice",
                                       "unit_id": prompt["unit_id"],
                                       "target_unit_id": choice})
            elif battle.pending_chain is not None:
                battle.perform_action({"type": "chain_skip"})
            elif battle.pending_followup_actions:
                battle.advance_followup_actions()
            else:
                break
        self.assertIsNone(battle.pending_damage_choice)
        for unit in (ally, enemy):
            self.assertEqual(unit.current_hp, 20 - battle.damage_rule.calculate_damage(4, unit.stat("defense")))
        remaining = [unit for unit in battle.player_units(1)
                     if unit.hero_code == "excel_r281"]
        self.assertEqual(len(remaining), 1)
        self.assertFalse(remaining[0].unit_id in old_ids)
        self.assertEqual(battle.owner_seat_for(remaining[0]), 3)
        self.assertEqual((remaining[0].base_stats.attack,
                          remaining[0].base_stats.defense,
                          remaining[0].base_stats.speed,
                          remaining[0].base_stats.attack_range,
                          remaining[0].base_stats.mana), (4, 4, 2, 2, 4))
        self.assertTrue(all(unit_id not in battle.turn_order_unit_ids
                            for unit_id in old_ids))
        self.assertIn(remaining[0].unit_id, battle.turn_order_unit_ids)

    def test_singularity_three_ai_routes_formal_use(self):
        from wujiang.tactical.heroes.mercury_hero_r281 import MercuryDivisionTrait

        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                battle, actor, ally, enemy = self.board()
                ally.position = Position(0, 0)
                extra = [MercuryDivisionTrait.successor(actor) for _ in range(2)]
                for child, cell in zip(extra, (Position(6, 3), Position(7, 3))):
                    battle.summon_unit(child, cell)
                battle.replace_hero_turn_slots([actor.unit_id],
                                               [actor.unit_id, *(unit.unit_id for unit in extra)])
                skill = actor.get_skill("mercury_singularity")
                action = next(row for row in battle.action_snapshot_for(actor)["actions"]
                              if row.get("code") == skill.code)
                standard = build_skill_candidates(
                    battle, actor, action, difficulty_profile("standard"),
                    instant_only=False)
                self.assertTrue(standard)
                payloads = [max(standard, key=lambda item: item.score).payload,
                            simple_skill(battle, actor, action),
                            tendency_skill(battle, actor, action)]
                payload = payloads[("standard", "simple", "tendency").index(route)]
                self.assertIsNotNone(payload)
                self.assertTrue(skill.can_use(battle, actor, payload)[0])
                battle.perform_action(payload)
                for _ in range(40):
                    prompt = battle.pending_damage_choice
                    if prompt is not None:
                        chooser = optional_choice_actor(battle, prompt["unit_id"])
                        choice = object_owned_optional_choice(
                            battle, chooser, prompt) if chooser is not None else None
                        self.assertIn(choice, prompt["options"])
                        battle.perform_action({"type": "damage_choice",
                                               "unit_id": prompt["unit_id"],
                                               "target_unit_id": choice})
                    elif battle.pending_chain is not None:
                        battle.perform_action({"type": "chain_skip"})
                    elif battle.pending_followup_actions:
                        battle.advance_followup_actions()
                    else:
                        break
                self.assertEqual(1, sum(unit.hero_code == "excel_r281"
                                        for unit in battle.player_units(1)))

    def test_defense_mercury_player_chain_selects_ally_then_landing(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units",
                        return_value=2):
            battle = create_battle(["excel_r281", "elite_soldier"], ["excel_r289"])
        actor = next(unit for unit in battle.player_units(1)
                     if unit.hero_code == "excel_r281")
        ally = next(unit for unit in battle.player_units(1) if unit is not actor)
        enemy = next(iter(battle.player_units(2)))
        actor.position, ally.position, enemy.position = (
            Position(3, 3), Position(4, 3), Position(5, 3))
        actor.max_health = actor.current_hp = 10
        ally.max_health = ally.current_hp = 10
        enemy.current_mana = 3
        battle.configure_turn_order([enemy.unit_id, actor.unit_id, ally.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                               "skill_code": "meteor_swallow",
                               "target_unit_id": ally.unit_id,
                               "choice_code": "paid"})
        self.assertIn("mercury_defense", [option.action_code for option
                      in battle.pending_chain.options_by_unit[actor.unit_id]])
        old_ally_position = ally.position
        battle.perform_action({"type": "chain_react", "unit_id": actor.unit_id,
                               "action_code": "mercury_defense"})
        for _ in range(10):
            if battle.pending_damage_choice is not None or battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        for expected in ("required_unit_selection", "required_placement"):
            prompt = battle.pending_damage_choice
            self.assertIsNotNone(prompt)
            self.assertEqual(prompt["kind"], expected)
            chosen = object_owned_optional_choice(battle, actor, prompt)
            self.assertIn(chosen, prompt["options"])
            battle.perform_action({"type": "damage_choice", "unit_id": actor.unit_id,
                                   "target_unit_id": chosen})
        self.assertNotEqual(ally.position, old_ally_position)
        self.assertEqual(actor.position, old_ally_position)
        for _ in range(20):
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        self.assertIsNone(battle.pending_chain)

    def test_defense_mercury_three_ai_reaction_routes(self):
        for route in ("standard", "simple", "tendency"):
            with self.subTest(route=route):
                with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units",
                                return_value=2):
                    battle = create_battle(["excel_r281", "elite_soldier"], ["excel_r289"])
                actor = next(unit for unit in battle.player_units(1)
                             if unit.hero_code == "excel_r281")
                ally = next(unit for unit in battle.player_units(1) if unit is not actor)
                enemy = next(iter(battle.player_units(2)))
                actor.position, ally.position, enemy.position = (
                    Position(3, 3), Position(4, 3), Position(5, 3))
                actor.max_health = actor.current_hp = 10
                ally.max_health = ally.current_hp = 10
                enemy.current_mana = 3
                battle.configure_turn_order([enemy.unit_id, actor.unit_id, ally.unit_id])
                battle.start_current_turn()
                battle.perform_action({"type": "skill", "unit_id": enemy.unit_id,
                                       "skill_code": "meteor_swallow",
                                       "target_unit_id": ally.unit_id,
                                       "choice_code": "paid"})
                queued = battle.pending_chain.queued_action
                option = next(item.to_public_dict() for item
                              in battle.pending_chain.options_by_unit[actor.unit_id]
                              if item.action_code == "mercury_defense")
                if route == "standard":
                    choices = build_reaction_candidates(
                        battle, actor, queued, option, difficulty_profile("standard"))
                    self.assertTrue(choices)
                    payload = max(choices, key=lambda item: item.score).payload
                elif route == "simple":
                    payload = simple_reaction(battle, actor, [option], "simple")
                else:
                    payload = tendency_reaction(battle, actor, [option], "tendency")
                self.assertIsNotNone(payload)
                self.assertEqual(payload["action_code"], "mercury_defense")
                battle.perform_action(payload)
                for _ in range(20):
                    prompt = battle.pending_damage_choice
                    if prompt is not None:
                        chosen = object_owned_optional_choice(battle, actor, prompt)
                        self.assertIn(chosen, prompt["options"])
                        battle.perform_action({"type": "damage_choice",
                                               "unit_id": prompt["unit_id"],
                                               "target_unit_id": chosen})
                    elif battle.pending_chain is not None:
                        battle.perform_action({"type": "chain_skip"})
                    else:
                        break
                self.assertNotEqual(ally.position, Position(4, 3))
                self.assertEqual(actor.position, Position(4, 3))


if __name__ == "__main__":
    unittest.main()
