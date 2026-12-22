"""R149 的龙鹰、熔岩点与悲歌规则。"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus
from wujiang.tactical.heroes.lava_valley_rider import (
    LavaDefenseDown, LavaDetonateSkill, LavaDragonHawk, LavaPoint, LavaSadSongSkill, LavaSadSongSpawnStatus, LavaSpraySkill,
    SummonLavaHawkSkill, owned_lava_hawks,
)
from wujiang.tactical.heroes.registry import create_battle, create_hero, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile, score_attack_payload
from wujiang.tactical.rooms.simple_ai import _attack_payload as simple_attack, _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _attack as tendency_attack, _skill_payload as tendency_skill


class R149ConfirmedHawkRules(unittest.TestCase):
    def board(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r031", "excel_r031")
        rider = next(unit for unit in battle.player_units(1) if not unit.is_summon)
        enemy = next(unit for unit in battle.player_units(2) if not unit.is_summon)
        rider.position, enemy.position = Position(2, 2), Position(5, 2)
        rider.skills.append(SummonLavaHawkSkill().bind(rider))
        rider.skills.append(LavaSpraySkill().bind(rider))
        rider.skills.append(LavaDetonateSkill().bind(rider))
        return battle, rider, enemy

    def summon(self, battle, rider):
        skill = rider.get_skill("lava_dragon_eagle")
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id, "skill_code": skill.code})
        return battle.mounted_unit_for(rider)

    def test_hawk_is_one_cell_flying_and_summon_has_legal_preview(self):
        battle, rider, enemy = self.board()
        skill = rider.get_skill("lava_dragon_eagle")
        self.assertEqual(skill.preview(battle, rider)["cells"], [rider.position.to_dict()])
        self.assertFalse(skill.preview(battle, rider)["requires_target"])
        self.assertFalse(skill.can_use(battle, rider, {"x": 3, "y": 2})[0])
        self.assertTrue(skill.ai_payload_candidates(battle, rider, {}))
        hawk = self.summon(battle, rider)
        self.assertEqual((hawk.stat("attack"), hawk.stat("defense"),
                          hawk.stat("speed"), hawk.stat("attack_range")), (3, 4, 4, 3))
        self.assertEqual(len(battle.unit_cells(hawk)), 1)
        self.assertTrue(hawk.has_flying)
        self.assertEqual(hawk.mount_owner_id, rider.unit_id)

    def test_three_ai_routes_offer_legal_hawk_summon(self):
        battle, rider, enemy = self.board()
        action = next(action for action in battle.action_snapshot_for(rider)["actions"]
                      if action.get("code") == "lava_dragon_eagle")
        standard = build_skill_candidates(battle, rider, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, rider, action),
                        tendency_skill(battle, rider, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(rider.get_skill("lava_dragon_eagle").can_use(battle, rider, payload)[0])

    def test_hawk_summon_and_spray_ai_ignore_stealthed_enemy_position(self):
        battle, rider, enemy = self.board()
        summon = rider.get_skill("lava_dragon_eagle")
        payload = {"type": "skill", "unit_id": rider.unit_id, "skill_code": summon.code}
        visible_score = summon.ai_payload_value(battle, rider, payload)
        enemy.add_status(InvincibleUntilActionStatus(), source=enemy)
        self.assertFalse(battle.unit_can_be_selected(enemy, actor=rider)[0])
        hidden_score = summon.ai_payload_value(battle, rider, payload)
        self.assertLess(hidden_score, visible_score)
        action = next(action for action in battle.action_snapshot_for(rider)["actions"]
                      if action.get("code") == summon.code)
        def ai_choices():
            standard = build_skill_candidates(battle, rider, action,
                                              difficulty_profile("standard"), instant_only=False)
            return ([(candidate.payload, candidate.score) for candidate in standard],
                    simple_skill(battle, rider, action), tendency_skill(battle, rider, action))
        hidden_choices = ai_choices()
        enemy.position = Position(8, 8)
        self.assertEqual(summon.ai_payload_value(battle, rider, payload), hidden_score)
        self.assertEqual(ai_choices(), hidden_choices)

        hawk = self.summon(battle, rider)
        enemy.position = Position(5, 2)
        attack = {"type": "attack", "unit_id": hawk.unit_id,
                  "target_unit_id": enemy.unit_id, "x": 5, "y": 2}
        self.assertLess(hawk.ai_policy.mark_attack_value(battle, hawk, enemy, attack), 0)
        self.assertIs(battle.mounted_unit_for(rider), hawk)
        spray = rider.get_skill("lava_spray")
        self.assertEqual(spray.ai_payload_value(battle, rider, {}), -20.0)
        enemy.remove_status(enemy.get_status("隐身"), battle)
        self.assertEqual(spray.ai_payload_value(battle, rider, {}), 90.0)

    def test_song_hawk_placement_preview_does_not_disclose_hidden_occupancy(self):
        battle, rider, enemy = self.board()
        summon = LavaSadSongSkill().bind(rider)
        rider.skills.append(summon)
        enemy.position = Position(3, 2)
        enemy.add_status(InvincibleUntilActionStatus(), source=enemy)
        self.assertFalse(battle.unit_can_be_selected(enemy, actor=rider)[0])
        hidden_preview = summon.preview(battle, rider)
        self.assertIn({"x": 3, "y": 2}, hidden_preview["cells"])
        hidden_candidates = summon.ai_payload_candidates(battle, rider, {})
        self.assertTrue(summon.can_use(battle, rider)[0])
        self.assertFalse(summon.can_use(battle, rider, {"x": 3, "y": 2})[0])
        def route_choices():
            action = next(action for action in battle.action_snapshot_for(rider)["actions"]
                          if action.get("code") == summon.code)
            standard = build_skill_candidates(battle, rider, action,
                                              difficulty_profile("standard"), instant_only=False)
            return ([(candidate.payload, candidate.score) for candidate in standard],
                    simple_skill(battle, rider, action), tendency_skill(battle, rider, action))
        hidden_routes = route_choices()
        enemy.position = Position(8, 8)
        self.assertEqual(summon.preview(battle, rider), hidden_preview)
        self.assertEqual(summon.ai_payload_candidates(battle, rider, {}), hidden_candidates)
        self.assertEqual(route_choices(), hidden_routes)
        enemy.position = Position(3, 2)
        enemy.remove_status(enemy.get_status("隐身"), battle)
        self.assertNotIn({"x": 3, "y": 2}, summon.preview(battle, rider)["cells"])

    def test_sad_song_turn_start_spawn_prompts_player_and_three_ai_routes(self):
        from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
        from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
        from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice

        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r149"], ["elite_soldier"])
        rider = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        rider.position, enemy.position = Position(2, 2), Position(5, 2)
        battle.mounted_unit_for(rider).position = rider.position
        battle.configure_turn_order([rider.unit_id, enemy.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id,
                               "skill_code": "lava_sad_song", "x": 1, "y": 2})
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt["kind"], "required_placement")
        self.assertIn("3,2", prompt["options"])
        for choose in (standard_choice, simple_choice, tendency_choice):
            self.assertIn(choose(battle)["target_unit_id"], prompt["options"])
        battle.perform_action({"type": "damage_choice", "unit_id": rider.unit_id,
                               "target_unit_id": "3,2"})
        hawk = next(hawk for hawk in owned_lava_hawks(battle, rider)
                    if hawk.position == Position(3, 2))
        self.assertEqual(hawk.mount_owner_id, rider.unit_id)
        self.assertTrue(hawk.can_act_on_entry_turn)
        self.assertTrue(hawk.can_take_turn_actions(battle))
        self.assertTrue(any("悲歌召唤" in line for line in battle.logs))
        battle.perform_action({"type": "attack", "unit_id": hawk.unit_id,
                               "target_unit_id": enemy.unit_id,
                               "x": enemy.position.x, "y": enemy.position.y})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertTrue(any(isinstance(status, LavaPoint) for status in enemy.statuses))

    def test_sad_song_prompt_keeps_hidden_occupied_cell_private(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(["excel_r149"], ["elite_soldier"])
        rider = next(iter(battle.player_units(1)))
        enemy = next(iter(battle.player_units(2)))
        rider.position, enemy.position = Position(2, 2), Position(3, 2)
        battle.mounted_unit_for(rider).position = rider.position
        enemy.add_status(InvincibleUntilActionStatus(), source=enemy)
        battle.configure_turn_order([rider.unit_id, enemy.unit_id])
        battle.start_current_turn()
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id,
                               "skill_code": "lava_sad_song", "x": 1, "y": 2})
        battle.perform_action({"type": "end_turn"})
        battle.perform_action({"type": "end_turn"})
        prompt = battle.pending_damage_choice
        self.assertIn("3,2", prompt["options"])
        with self.assertRaises(ActionError):
            battle.perform_action({"type": "damage_choice", "unit_id": rider.unit_id,
                                   "target_unit_id": "3,2"})
        self.assertIsNotNone(battle.pending_damage_choice)
        fallback = next(option for option in prompt["options"] if option != "3,2")
        battle.perform_action({"type": "damage_choice", "unit_id": rider.unit_id,
                               "target_unit_id": fallback})
        self.assertIsNone(battle.pending_damage_choice)
        self.assertEqual(len(owned_lava_hawks(battle, rider)), 3)

    def test_complete_kit_is_public_and_rider_hit_reduces_defense(self):
        rider = create_hero("excel_r149", 1)
        self.assertEqual([skill.code for skill in rider.skills],
                         ["lava_dragon_eagle", "protection", "remote_dragon_breath",
                          "chain_pull", "lava_spray", "lava_sad_song", "lava_detonate"])
        self.assertTrue(any(entry["code"] == "excel_r149" for entry in list_heroes()))
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r149", "excel_r031")
        rider = next(unit for unit in battle.player_units(1) if not unit.is_summon)
        enemy = next(unit for unit in battle.player_units(2) if not unit.is_summon)
        before = enemy.stat("defense")
        battle.resolve_attack_damage(rider, enemy, action_name="龙骑士普攻")
        self.assertEqual(enemy.stat("defense"), max(1, before - 1))

    def test_unblocked_hawk_basic_hit_is_non_damage_and_source_marked(self):
        battle, rider, enemy = self.board()
        hawk = self.summon(battle, rider)
        hp = enemy.current_hp
        defense = enemy.stat("defense")
        ctx = battle.resolve_attack_damage(hawk, enemy, action_name="龙鹰普攻")
        self.assertFalse(ctx.cancelled)
        self.assertEqual(enemy.current_hp, hp)
        points = [status for status in enemy.statuses if isinstance(status, LavaPoint)]
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0].hawk_id, hawk.unit_id)
        self.assertEqual(enemy.stat("defense"), max(1, defense - 1))
        self.assertEqual(len([status for status in enemy.statuses
                              if isinstance(status, LavaDefenseDown)]), 1)

    def test_shielded_hawk_hit_adds_no_mark(self):
        battle, rider, enemy = self.board()
        hawk = self.summon(battle, rider)
        enemy.add_temporary_shields(1)
        ctx = battle.resolve_attack_damage(hawk, enemy, action_name="龙鹰普攻")
        self.assertTrue(ctx.cancelled)
        self.assertFalse(any(isinstance(status, LavaPoint) for status in enemy.statuses))
        self.assertFalse(any(isinstance(status, LavaDefenseDown) for status in enemy.statuses))

    def test_three_ai_routes_value_a_confirmed_mark_without_phantom_hp_damage(self):
        battle, rider, enemy = self.board()
        hawk = self.summon(battle, rider)
        enemy.stat_minimums["defense"] = 1.0
        enemy.base_stats.defense = 4
        payload = {"type": "attack", "unit_id": hawk.unit_id,
                   "target_unit_id": enemy.unit_id,
                   "x": enemy.position.x, "y": enemy.position.y}
        snapshot = {"actions": [{"kind": "attack", "available": True,
                                 "preview": {"target_unit_ids": [enemy.unit_id]}}]}
        policy = hawk.ai_policy
        expected = policy.mark_attack_value(battle, hawk, enemy, payload)
        self.assertGreater(expected, 0)
        self.assertEqual(score_attack_payload(battle, hawk, payload, difficulty_profile("standard")), expected)
        self.assertEqual(simple_attack(battle, hawk, snapshot), payload)
        self.assertEqual(tendency_attack(battle, hawk, snapshot), payload)
        self.assertEqual(enemy.current_hp, enemy.max_health)
        enemy.add_temporary_shields(1)
        shield_score = policy.mark_attack_value(battle, hawk, enemy, payload)
        self.assertGreater(shield_score, 0)
        self.assertLess(shield_score, expected)

    def test_spray_requires_mount_and_adds_three_attacks(self):
        battle, rider, enemy = self.board()
        spray = rider.get_skill("lava_spray")
        self.assertFalse(spray.can_use(battle, rider)[0])
        hawk = self.summon(battle, rider)
        self.assertTrue(spray.can_use(battle, rider)[0])
        before = hawk.attack_actions_per_turn()
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id,
                               "skill_code": "lava_spray"})
        self.assertEqual(hawk.attack_actions_per_turn(), before + 3)
        self.assertFalse(spray.can_use(battle, rider)[0])

    def test_detonation_selects_a_mark_and_queues_chainable_skill_damage(self):
        battle, rider, enemy = self.board()
        hawk = self.summon(battle, rider)
        battle.resolve_attack_damage(hawk, enemy, action_name="龙鹰普攻")
        detonate = rider.get_skill("lava_detonate")
        self.assertTrue(detonate.can_use(battle, rider)[0])
        self.assertIn(enemy.unit_id, detonate.preview(battle, rider)["target_unit_ids"])
        before = enemy.current_hp
        with mock.patch.object(battle, "optional_position_choice", return_value=f"{enemy.unit_id}:0"):
            detonate.execute(battle, rider, {})
        self.assertFalse(any(isinstance(status, LavaPoint) for status in enemy.statuses))
        self.assertEqual(len(battle.pending_followup_actions), 1)
        queued = battle.pending_followup_actions[0]
        self.assertEqual(queued.target_unit_ids, [enemy.unit_id])
        self.assertTrue(queued.hostile)
        battle.advance_followup_actions()
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertLess(enemy.current_hp, before)

    def test_detonation_of_known_mark_does_not_reveal_hidden_target_state(self):
        battle, rider, enemy = self.board()
        hawk = self.summon(battle, rider)
        battle.resolve_attack_damage(hawk, enemy, action_name="龙鹰普攻")
        detonate = rider.get_skill("lava_detonate")
        self.assertIn(enemy.unit_id, detonate.preview(battle, rider)["target_unit_ids"])
        enemy.add_status(InvincibleUntilActionStatus(), source=enemy)
        self.assertTrue(detonate.can_use(battle, rider)[0])
        hidden_preview = detonate.preview(battle, rider)
        self.assertEqual(hidden_preview["cells"], [])
        self.assertEqual(hidden_preview["target_unit_ids"], [])
        value = detonate.ai_payload_value(battle, rider, {})
        enemy.position = Position(8, 8)
        enemy.current_hp = 0.25
        enemy.base_stats.defense += 4
        self.assertEqual(detonate.preview(battle, rider), hidden_preview)
        self.assertEqual(detonate.ai_payload_value(battle, rider, {}), value)
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id,
                               "skill_code": detonate.code})
        prompt = battle.pending_damage_choice
        self.assertIn(f"{enemy.unit_id}:0", prompt["options"])
        battle.perform_action({"type": "damage_choice", "unit_id": rider.unit_id,
                               "target_unit_id": f"{enemy.unit_id}:0"})

    def test_formal_detonation_prompt_and_three_ai_candidates(self):
        battle, rider, enemy = self.board()
        hawk = self.summon(battle, rider)
        battle.resolve_attack_damage(hawk, enemy, action_name="龙鹰普攻")
        action = next(action for action in battle.action_snapshot_for(rider)["actions"]
                      if action.get("code") == "lava_detonate")
        standard = build_skill_candidates(battle, rider, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, rider, action),
                        tendency_skill(battle, rider, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(rider.get_skill("lava_detonate").can_use(battle, rider, payload)[0])
        before = enemy.current_hp
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id,
                               "skill_code": "lava_detonate"})
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt)
        self.assertEqual(prompt["kind"], "required_option_selection")
        choice = next(item for item in prompt["options"] if item != "done")
        battle.perform_action({"type": "damage_choice", "unit_id": rider.unit_id,
                               "target_unit_id": choice})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertLess(enemy.current_hp, before)

    def test_two_marks_create_two_independent_chainable_effects(self):
        battle, rider, enemy = self.board()
        enemy.max_health = enemy.current_hp = 10.0
        hawk = self.summon(battle, rider)
        for _ in range(2):
            battle.resolve_attack_damage(hawk, enemy, action_name="龙鹰普攻")
        detonate = rider.get_skill("lava_detonate")
        prior_damage_logs = sum("受到" in entry and "点伤害" in entry for entry in battle.logs)
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id,
                               "skill_code": detonate.code})
        first = battle.pending_damage_choice
        first_choice = next(option for option in first["options"] if option != "done")
        self.assertGreater(detonate.ai_optional_choice_score(
            battle, rider, first, first_choice), 0)
        battle.perform_action({"type": "damage_choice", "unit_id": rider.unit_id,
                               "target_unit_id": first_choice})
        second = battle.pending_damage_choice
        self.assertIn("done", second["options"])
        second_choice = next(option for option in second["options"] if option != "done")
        battle.perform_action({"type": "damage_choice", "unit_id": rider.unit_id,
                               "target_unit_id": second_choice})
        while battle.pending_chain is not None:
            battle.perform_action({"type": "chain_skip"})
        self.assertFalse(any(isinstance(status, LavaPoint) for status in enemy.statuses))
        self.assertGreaterEqual(sum("受到" in entry and "点伤害" in entry
                                    for entry in battle.logs) - prior_damage_logs, 2)


class NewBatch149BehaviorTests(unittest.TestCase):
    def board(self):
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r149", "elite_soldier")
        rider = next(unit for unit in battle.player_units(1) if not unit.is_summon)
        enemy = next(unit for unit in battle.player_units(2) if not unit.is_summon)
        rider.position, enemy.position = Position(2, 2), Position(5, 2)
        battle.mounted_unit_for(rider).position = rider.position
        battle.configure_turn_order([rider.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, rider, enemy

    def cast_song(self, battle, rider):
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id,
                               "skill_code": "lava_sad_song", "x": 3, "y": 2})
        hawk, = [hawk for hawk in owned_lava_hawks(battle, rider) if hawk.from_sad_song]
        return hawk

    def test_primary_hawk_has_its_own_recall_slot_and_song_hawks_do_not_reset_it(self):
        battle, rider, _ = self.board()
        primary = battle.mounted_unit_for(rider)
        self.assertIsInstance(primary, LavaDragonHawk)
        self.assertFalse(primary.from_sad_song)
        self.assertTrue(primary.can_take_turn_actions(battle))
        ordinary = rider.get_skill("lava_dragon_eagle")
        self.assertEqual(ordinary.uses_this_battle, 0)
        self.assertFalse(ordinary.can_use(battle, rider)[0])
        self.assertFalse(ordinary.ai_payload_candidates(battle, rider, {}))
        primary.alive = False
        battle.cleanup_dead_units()
        for _ in range(2):
            battle.perform_action({"type": "end_turn"})
        self.assertFalse(ordinary.can_use(battle, rider)[0])
        for _ in range(2):
            battle.perform_action({"type": "end_turn"})
        extra = self.cast_song(battle, rider)
        self.assertTrue(ordinary.can_use(battle, rider)[0])
        battle.perform_action({"type": "move", "unit_id": rider.unit_id, "x": 3, "y": 2})
        self.assertIs(battle.mounted_unit_for(rider), extra)
        self.assertFalse(ordinary.can_use(battle, rider)[0])
        extra.alive = False
        battle.cleanup_dead_units()
        self.assertFalse(rider.has_status("龙鹰重召冷却"))
        self.assertTrue(ordinary.can_use(battle, rider)[0])
        battle.perform_action({"type": "skill", "unit_id": rider.unit_id, "skill_code": ordinary.code})
        replacement = battle.mounted_unit_for(rider)
        self.assertIsNotNone(replacement)
        self.assertFalse(replacement.from_sad_song)
        self.assertFalse(replacement.can_take_turn_actions(battle))

    def test_song_first_hawk_acts_and_five_future_turns_do_not_expire_hawks(self):
        battle, rider, _ = self.board()
        song = rider.get_skill("lava_sad_song")
        self.assertIsInstance(song, LavaSadSongSkill)
        self.assertEqual(song.max_uses_per_battle, 1)
        self.assertEqual(song.cooldown_turns, 0)
        self.assertIn({"x": 3, "y": 2}, song.preview(battle, rider)["cells"])
        opening = self.cast_song(battle, rider)
        self.assertTrue(opening.can_take_turn_actions(battle))
        self.assertFalse(song.can_use(battle, rider)[0])
        status = rider.get_status("悲歌召鹰")
        self.assertIsInstance(status, LavaSadSongSpawnStatus)
        self.assertEqual(status.duration, 5)

        with mock.patch.object(battle, "optional_position_choice",
                               side_effect=lambda _actor, options, **_kwargs: options[0]):
            for remaining in range(4, -1, -1):
                status.on_owner_turn_start(battle)
                self.assertEqual(len(owned_lava_hawks(battle, rider)), 7 - remaining)
                if remaining:
                    self.assertEqual(status.duration, remaining)
                else:
                    self.assertIsNone(rider.get_status("悲歌召鹰"))
        self.assertTrue(all(hawk.alive for hawk in owned_lava_hawks(battle, rider)))
        self.assertEqual(song.uses_this_battle, 1)

    def test_song_resets_when_only_mounted_hawk_remains(self):
        battle, rider, _ = self.board()
        hawk = self.cast_song(battle, rider)
        hawk.alive = False
        battle.cleanup_dead_units()
        self.assertFalse(rider.has_status("龙鹰重召冷却"))
        song = rider.get_skill("lava_sad_song")
        song.on_owner_turn_start(battle)
        self.assertEqual(song.uses_this_battle, 0)
        self.assertIsNone(rider.get_status("悲歌召鹰"))
        self.assertTrue(song.can_use(battle, rider)[0])

    def test_song_placement_has_three_ai_routes(self):
        battle, rider, _ = self.board()
        action = next(item for item in battle.action_snapshot_for(rider)["actions"]
                      if item.get("code") == "lava_sad_song")
        standard = build_skill_candidates(battle, rider, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda item: item.score).payload,
                        simple_skill(battle, rider, action),
                        tendency_skill(battle, rider, action)):
            self.assertIsNotNone(payload)
            self.assertTrue(rider.get_skill("lava_sad_song").can_use(battle, rider, payload)[0])


if __name__ == "__main__":
    unittest.main()
