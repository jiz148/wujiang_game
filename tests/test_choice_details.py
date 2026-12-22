"""Player-only previews for public battle choices, independent of AI snapshots."""
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, Position, _id_counter
from wujiang.tactical.heroes.base import _unit_counter
from wujiang.tactical.heroes.insect_master import MistBug
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.choice_details import ChoiceDetails, add_choice_details
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


def duel(actor_row=209, enemy_row=338):
    battle = Battle(width=10, height=10)
    actor = create_hero(f"excel_r{actor_row:03d}", 1)
    target = create_hero(f"excel_r{enemy_row:03d}", 2)
    battle.add_unit(actor, Position(2, 3))
    battle.add_unit(target, Position(4, 3))
    actor.owner_seat_id = 1
    target.owner_seat_id = 2
    battle.configure_turn_order([actor.unit_id, target.unit_id])
    battle.start_battle()
    return battle, actor, target


def action(battle, code):
    view = battle_state_for_viewer(battle, 1, 1)
    return next(row for row in view["active_units"][0]["actions"]["actions"] if row["code"] == code)


def copied(battle, wrapper, source, code):
    targets = action(battle, wrapper)["preview"]["selection"]["targets"]
    target = next(t for t in targets if t["unit_id"] == source.unit_id)
    return next(s["choice_detail"] for s in target["skills"] if s["code"] == code)


class ChoiceDetailsTests(unittest.TestCase):
    def test_heaven_eye_evil_god_original_traits_expire_and_are_private_to_controller(self):
        battle, actor, enemy = duel()
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="kotaro_heaven_eye",
                                   target_unit_id=enemy.unit_id))
        prompt = battle_state_for_viewer(battle, 1, 1)["pending_damage_choice"]
        details = prompt["option_details"]
        self.assertEqual(prompt["choice_context"]["option_labels"], {"0": "特性2、3", "1": "特性4"})
        self.assertEqual(battle.pending_damage_choice["choice_context"]["option_labels"]["1"], enemy.traits[1].name)
        self.assertEqual(details["1"], dict(kind="trait", name="特性4", trait_number=4, source=enemy.name,
                                            description="每个回合结束后血变满"))
        self.assertEqual(details["0"]["name"], "特性2、3")
        self.assertEqual(details["0"]["description"], enemy.to_public_dict(battle)["traits"][0]["source_text"])
        self.assertIn("此单位攻为", details["0"]["description"])
        self.assertIn("此单位守为", details["0"]["description"])
        self.assertNotIn("血变满", details["0"]["description"])
        self.assertNotIn("option_details", battle.pending_damage_choice)
        self.assertNotIn("option_details", battle.to_public_dict()["pending_damage_choice"])
        for player, seat in ((1, 2), (2, 2), (None, None)):
            prompt = battle_state_for_viewer(battle, player, seat)["pending_damage_choice"]
            self.assertNotIn("option_details", prompt)
        battle.perform_action(dict(type="damage_choice", unit_id=actor.unit_id, target_unit_id="1"))
        status = next(row for row in actor.to_public_dict(battle)["statuses"] if row["name"] == "天眼借特性")
        self.assertEqual(status["trait_number"], 4)
        self.assertEqual(status["trait_label"], "特性4")
        self.assertEqual(status["description"], "临时获得特性4。每个回合结束后血变满")
        self.assertEqual(actor.get_status("天眼借特性").borrowed.name, enemy.traits[1].name)
        self.assertIn("下个回合结束时到期", action(battle, "kotaro_heaven_eye")["duration_text"])

    def test_heaven_eye_keeps_linked_clauses_together_and_preserves_their_numbers(self):
        battle, actor, enemy = duel()
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="kotaro_heaven_eye",
                                   target_unit_id=enemy.unit_id))
        self.assertEqual(battle.pending_damage_choice["options"], ["0", "1"])
        battle.perform_action(dict(type="damage_choice", unit_id=actor.unit_id, target_unit_id="0"))
        status = actor.get_status("天眼借特性")
        row = status.to_public_dict(battle)
        self.assertEqual((row["trait_number"], row["trait_label"]), (2, "特性2、3"))
        self.assertEqual(status.borrowed.original_text(), "；".join(enemy.raw_trait_text.split("；")[1:3]))
        self.assertIn("临时获得特性2、3。", row["description"])
        self.assertIn("的特性2、3。", battle.logs[-1])

    def test_heaven_eye_sorts_only_public_options_when_a_returned_trait_is_last(self):
        battle, actor, enemy = duel(209, 306)
        enemy.traits.append(enemy.traits.pop(0))  # The same order as a return after plunder.
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="kotaro_heaven_eye",
                                   target_unit_id=enemy.unit_id))
        prompt = battle_state_for_viewer(battle, 1, 1)["pending_damage_choice"]
        self.assertEqual(prompt["options"], ["1", "0"])
        self.assertEqual(battle.pending_damage_choice["options"], ["0", "1"])
        self.assertEqual(prompt["choice_context"]["option_labels"], {"0": "特性4", "1": "特性1、2、3、5、6"})
        battle.perform_action(dict(type="damage_choice", unit_id=actor.unit_id,
                                   target_unit_id=prompt["options"][0]))
        status = actor.get_status("天眼借特性")
        self.assertEqual(status.trait_label, "特性1、2、3、5、6")
        self.assertEqual(status.borrowed.name, enemy.traits[1].name)
        self.assertNotIn("可穿人", status.description)

    def test_spirit_medium_full_card_and_individual_choices_use_the_same_source_positions(self):
        battle, actor, _ = duel(125, 280)
        dead = create_hero("excel_r338", 1)
        dead.owner_seat_id = 1
        battle.add_unit(dead, Position(6, 5))
        dead.alive = False
        battle.cleanup_dead_units()
        medium = actor.get_skill("spirit_medium")
        selection = action(battle, medium.code)["preview"]["selection"]
        card = selection["candidates"][0]["choice_detail"]
        self.assertEqual([(row["name"], row["description"]) for row in card["traits"]],
                         [(f"特性{i}", text) for i, text in enumerate(dead.raw_trait_text.split("；"), 1)])
        cell = medium.landings(battle, actor, dead)[0]
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code=medium.code,
                                   revive_unit_id=dead.unit_id, x=cell.x, y=cell.y))
        while battle.pending_chain:
            battle.perform_action(dict(type="chain_skip"))
        prompt = battle_state_for_viewer(battle, 1, 1)["pending_damage_choice"]
        key = f"{dead.unit_id}:trait:0"
        self.assertEqual(prompt["choice_context"]["option_labels"][key], f"{dead.name} 的特性2、3")
        self.assertEqual(prompt["option_details"][key]["name"], "特性2、3")
        battle.perform_action(dict(type="damage_choice", unit_id=actor.unit_id, target_unit_id=key))
        self.assertIn("的特性2、3。", battle.logs[-1])
        self.assertEqual(actor.traits[-1].original_text(), prompt["option_details"][key]["description"])

    def test_numbered_choices_use_card_order_and_keep_action_keys(self):
        battle, actor, enemy = duel(39, 146)
        for skill in ("plunder", "deceptive_space"):
            with self.subTest(skill=skill):
                selection = action(battle, skill)["preview"]["selection"]
                entries = selection["options_by_target"][enemy.unit_id]
                choices = [r for r in entries if r["code"].startswith("trait:")]
                self.assertEqual([row["label"] for row in choices], ["特性1", "特性2"])
                self.assertEqual([row["choice_detail"]["description"] for row in choices],
                                 enemy.raw_trait_text.split("；"))
                self.assertEqual([row["code"] for row in choices],
                                 ["trait:" + trait.component_id for trait in enemy.traits])

    def test_thousand_needles_second_trait_keeps_its_number_through_plunder_and_return(self):
        battle, actor, enemy = duel(39, 280)
        self.assertIn("第二个特性", enemy.raw_skill_text)
        printed = enemy.raw_trait_text.split("；")
        keys = ["trait:" + trait.component_id for trait in enemy.traits]

        def choices():
            options = action(battle, "deceptive_space")["preview"]["selection"]["options_by_target"]
            return [(r["code"], r["label"], r["choice_detail"]["description"]) for r in options[enemy.unit_id]]

        expected = [(key, f"特性{i}", text) for i, (key, text) in enumerate(zip(keys, printed), 1)]
        self.assertEqual(choices(), expected)
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="plunder",
                                   target_unit_id=enemy.unit_id, option_code=keys[0]))
        while battle.pending_chain:
            battle.perform_action(dict(type="chain_skip"))
        self.assertEqual(choices(), expected[1:])
        actor.remove_status(actor.get_status("豪夺持有"), battle)
        # Returning the actual component appends it. Only the player-facing
        # menu is sorted. IDs, resolution and AI order are unchanged.
        self.assertEqual(choices(), expected)
        self.assertEqual(["trait:" + t.component_id for t in enemy.traits], [*keys[1:], keys[0]])

    def test_native_traits_with_no_fragment_show_original_text_in_prompt(self):
        battle, actor, _ = duel()
        enemy = create_hero("fire_funeral", 2)
        battle.add_unit(enemy, Position(6, 5))
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="kotaro_heaven_eye",
                                   target_unit_id=enemy.unit_id))
        prompt = battle_state_for_viewer(battle, 1, 1)["pending_damage_choice"]
        for index, text in enumerate(enemy.raw_trait_text.split("；")):
            self.assertEqual(prompt["option_details"][str(index)]["description"], text)

    def test_plundered_native_trait_retains_donor_wording_on_another_card(self):
        battle, actor, _ = duel(39, 146)
        source = create_hero("fire_funeral", 2)
        battle.add_unit(source, Position(3, 4))
        options = action(battle, "plunder")["preview"]["selection"]["options_by_target"][source.unit_id]
        row = next(row for row in options if row["label"] == "特性1")
        old_name = source.traits[0].name
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="plunder",
                                   target_unit_id=source.unit_id, option_code=row["code"]))
        while battle.pending_chain:
            battle.perform_action(dict(type="chain_skip"))
        copied_trait = actor.to_public_dict(battle)["traits"][-1]
        self.assertEqual(copied_trait["name"], old_name)
        self.assertEqual(copied_trait["source_text"], source.raw_trait_text.split("；")[0])
        self.assertNotIn(old_name, actor.get_status("豪夺持有").description)
        self.assertIn("豪夺【特性1】", battle.logs[-1])

    def test_release_shows_number_and_original_but_submits_the_existing_code(self):
        battle, actor, _ = duel(121)
        options = action(battle, "contract_release")["preview"]["selection"]["options"]
        self.assertEqual(options[0]["label"], "特性1")
        self.assertEqual(options[0]["choice_detail"]["description"], "飞行")
        self.assertEqual(options[0]["code"], "trait:0:飞行")
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="contract_release",
                                   option_code=options[0]["code"]))
        self.assertFalse(actor.has_flying)
        remaining = action(battle, "contract_release")["preview"]["selection"]["options"]
        self.assertEqual([row["label"] for row in remaining], ["特性2", "特性3", "特性4"])
        self.assertEqual(remaining[0]["code"], "trait:0:可格挡反击")

    def test_granted_flight_is_a_separate_third_trait(self):
        from wujiang.tactical.heroes.common import FlyingTrait
        battle, mage, _ = duel(146)
        mage.traits.append(FlyingTrait().bind(mage))
        traits = mage.to_public_dict(battle)["traits"]
        self.assertEqual([t.get("source_text") or t.get("source_fragment") for t in traits],
                         [*mage.raw_trait_text.split("；"), "飞行"])
        self.assertEqual(mage.traits[-1].display_label(), "特性3")

    def test_unpublished_source_cannot_be_looked_up_using_private_prompt_context(self):
        battle, actor, enemy = duel()
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="kotaro_heaven_eye",
                                   target_unit_id=enemy.unit_id))
        state = battle.to_public_dict()
        state["active_units"] = [dict(unit_id=actor.unit_id)]
        state["units"] = [u for u in state["units"] if u["id"] != enemy.unit_id]
        add_choice_details(battle, state)
        exposed = json.dumps(state["pending_damage_choice"].get("option_details"), ensure_ascii=False)
        self.assertNotIn("血变满", exposed)
        self.assertNotIn("最高的守", exposed)

    def test_copied_cast_uses_caster_quote_and_preserves_separate_resource(self):
        battle, _, source = duel(22, 306)
        storm = copied(battle, "mimic_skill", source, "electronic_storm")
        self.assertIn("直线移动格数 − 3", storm["cost"])
        self.assertIn("最低 0 魔", storm["cost"])
        battle, _, source = duel(22, 324)
        crow = copied(battle, "mimic_skill", source, "super_messenger_crow")
        self.assertEqual(crow["cost"], "不费魔")
        self.assertIn("攻1守3速5范1", crow["description"])
        battle, _, source = duel(22, 279)
        self.assertEqual(copied(battle, "mimic_skill", source, "goblin_emperor_elite")["cost"], "费 2 魔力点")
        battle, _, source = duel(22, 103)
        self.assertIn("总魔耗减 3", copied(battle, "mimic_skill", source, "crude_mana_conversion")["cost"])

    def test_release_quotes_zero_mana_and_storage_window(self):
        battle, actor, source = duel(140, 324)
        actor.skill_map()["xiaoyue_release"].store(actor, source, source.skill_map()["super_messenger_crow"])
        self.assertEqual(copied(battle, "xiaoyue_release", source, "super_messenger_crow")["cost"], "不费魔")
        self.assertIn("第 2 次本人轮末", action(battle, "xiaoyue_release")["duration_text"])

    def test_free_cast_pools_are_separate_from_normal_uses(self):
        battle, actor, _ = duel(292, 170)
        skill = next(s for s in actor.skills if s.name == "神风")
        skill.sync_turn_scope(battle)
        skill.uses_this_turn = skill.free_uses_this_turn = 1
        self.assertEqual(action(battle, skill.code)["duration_text"], "本轮常规剩 1 次 · 额外剩 0 次")
        battle, actor, _ = duel(324, 170)
        crow = actor.skill_map()["super_messenger_crow"]
        crow.sync_turn_scope(battle)
        crow.uses_this_turn = 2
        self.assertEqual(action(battle, crow.code)["duration_text"], "本轮免费剩 1 次")

    def test_new_grant_resets_donor_charges_and_preserves_original(self):
        battle, _, enemy = duel(39, 170)
        enemy.skill_map()["world_tree"].uses_this_battle = 1
        selection = action(battle, "plunder")["preview"]["selection"]
        options = selection["options_by_target"][enemy.unit_id]
        tree = next(row["choice_detail"] for row in options if row["label"].startswith("世界树"))
        self.assertIn("藤蔓", tree["description"])
        self.assertIn("本场剩 1 次", tree["remaining"])
        self.assertIn("暂持 3 个本人轮", tree["remaining"])
        self.assertEqual(enemy.skill_map()["world_tree"].uses_this_battle, 1)

    def test_duration_is_attached_to_the_granted_action(self):
        battle, actor, enemy = duel(288, 170)
        battle.perform_action(dict(type="skill", skill_code="golden_cabinet", unit_id=actor.unit_id,
                                   target_unit_id=enemy.unit_id, copied_skill_code="world_tree"))
        note = action(battle, "world_tree")["duration_text"]
        self.assertIn("免费剩 1 次", note)
        self.assertIn("第 2 次本人轮末", note)
        self.assertNotIn("duration_text", action(battle, "fly_leap"))

    def test_summon_card_is_derived_without_rolling_or_instantiating(self):
        battle, actor, _ = duel(170)
        state = battle_state_for_viewer(battle, 1, 1)
        snapshot = battle.action_snapshot_for(actor)
        before = deepcopy(snapshot)
        state["active_units"][0]["actions"] = {"actions": [dict(a) for a in snapshot["actions"]]}
        checkpoint = (_id_counter.peek(), _unit_counter.peek(), random.getstate())
        add_choice_details(battle, state)
        self.assertEqual(checkpoint, (_id_counter.peek(), _unit_counter.peek(), random.getstate()))
        self.assertEqual(snapshot, before)
        actions = state["active_units"][0]["actions"]["actions"]
        tree = next(row["choice_detail"] for row in actions if row["code"] == "world_tree")
        self.assertEqual(tree["stats"], dict(attack=0, defense=7, speed=0, attack_range=1, mana=0))
        self.assertIn("藤蔓", tree["skills"][0]["name"])
        self.assertIn("魔免", tree["traits"][0]["name"])
        self.assertNotIn("choice_detail", json.dumps(battle.action_snapshot_for(actor)))
        battle, _, _ = duel(55)
        actions = battle_state_for_viewer(battle, 1)["active_units"][0]["actions"]["actions"]
        random_stats = next(x for x in actions if x["name"] == "追随者")["choice_detail"]["stats"]
        self.assertEqual(random_stats["attack"], "1–6")

    def test_spawn_choice_shows_the_actual_insect_for_each_position(self):
        battle, _, _ = duel()
        bug = MistBug(1)
        reader = ChoiceDetails(battle_state_for_viewer(battle, 1), battle)
        prompt = {"options": ["bitter:1,1", "strange:1,1"]}
        reader.prompt(prompt, {"skills": []}, bug.traits, {"source_unit_id": bug.unit_id})
        cards = prompt["option_details"]
        self.assertEqual(cards["bitter:1,1"]["name"], "苦虫")
        self.assertEqual(cards["strange:1,1"]["name"], "怪虫")
        self.assertIn("defense", cards["strange:1,1"]["stats"])

    def test_shared_summon_mechanics_do_not_imply_shared_traits(self):
        for row, expected in ((344, "离开召唤者"), (162, "普攻重置移动"), (298, "4本人轮")):
            with self.subTest(row=row):
                battle, _, _ = duel(row, 170)
                actions = battle_state_for_viewer(battle, 1)["active_units"][0]["actions"]["actions"]
                card = next(x["choice_detail"] for x in actions if "choice_detail" in x)
                self.assertIn(expected, card["traits"][0]["name"])

    def test_multiple_effects_are_distinct_and_large_menus_share_one_template(self):
        battle, actor, _ = duel(384, 170)
        with patch.object(Battle, "roll_chance", return_value=True):
            battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="natural_blessing"))
        details = battle_state_for_viewer(battle, 1)["pending_damage_choice"]["option_details"]
        self.assertIn("持续 1 轮", details["strength"]["description"])
        self.assertIn("回满生命", details["restore"]["description"])
        battle, _, _ = duel(351, 170)
        rows = action(battle, "heat_conduction")["preview"]["selection"]["choices"]
        effects = {r["code"]: r["choice_detail"]["description"] for r in rows}
        self.assertIn("1/4 生命", effects["heal"])
        self.assertIn("1 魔", effects["mana"])
        battle, _, _ = duel(289, 170)
        selection = action(battle, "meteor_contract")["preview"]["selection"]
        self.assertIn("乘以 42%", selection["choice_template"].format(choice="42%"))
        self.assertEqual(len(selection["options"]), 101)
        self.assertTrue(all("choice_detail" not in option for option in selection["options"]))


if __name__ == "__main__":
    unittest.main()
