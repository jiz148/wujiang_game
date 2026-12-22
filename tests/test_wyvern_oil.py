import unittest
from unittest.mock import patch

from wujiang.tactical.engine.core import ActionError, Position
from wujiang.tactical.heroes.mechanics.iaido import PierceImmunityTrait
from wujiang.tactical.heroes.mechanics.oil_counter import add_oil, oil_count
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms import ai_router, simple_ai, tendency
from wujiang.tactical.rooms.ai import choose_damage_choice_action, choose_turn_action


class WyvernOilTests(unittest.TestCase):
    def arena(self, opponent="bard"):
        battle = create_battle("excel_r323", opponent)
        rider, enemy = (next(iter(battle.hero_units(side))) for side in (1, 2))
        mount = battle.mounted_unit_for(rider)
        rider.position = mount.position = Position(2, 2)
        enemy.position = Position(3, 2)
        battle.configure_turn_order([rider.unit_id, enemy.unit_id])
        battle.start_current_turn()
        return battle, rider, mount, enemy

    def splash(self, rider, x=3):
        return dict(type="skill", unit_id=rider.unit_id, skill_code="oil_splash",
                    cells=[dict(x=i, y=j) for i in range(x, x + 3) for j in range(2, 5)])

    def settle(self, battle):
        for _ in range(20):
            if not battle.pending_chain:
                return
            battle.perform_action({"type": "chain_skip"})
        self.fail("Unresolved chain")

    def test_area_cost_piercing_magic_immunity_and_one_mark_per_actual_unit(self):
        battle, rider, mount, enemy = self.arena()
        enemy.magic_immunity, enemy.shields = True, 1
        before = enemy.current_hp, mount.current_hp
        battle.perform_action(self.splash(rider, 1))
        self.settle(battle)
        self.assertEqual((enemy.current_hp, mount.current_hp), before)
        self.assertEqual((oil_count(rider), oil_count(mount), oil_count(enemy)), (0, 1, 1))
        self.assertEqual((enemy.shields, rider.current_mana), (0, 2.5))
        self.assertFalse(rider.get_skill("oil_splash").can_use(battle, rider)[0])
        self.assertEqual(enemy.get_status("泼油计数点").to_public_dict(battle)["points"], 1)

    def test_legal_clipping_and_invalid_range(self):
        battle, rider, _, _ = self.arena()
        skill = rider.get_skill("oil_splash")
        preview = skill.preview(battle, rider)["selection"]["patterns"]
        self.assertIn([dict(x=0, y=0)], preview)
        self.assertIn(self.splash(rider, 5)["cells"], preview)
        with self.assertRaises(ActionError):
            battle.perform_action(self.splash(rider, 7))
        self.assertEqual(rider.current_mana, 3)

    def test_oil_does_not_override_dodge_effect_immunity_or_pierce_immunity(self):
        for defense in ("dodge", "effect", "shield"):
            with self.subTest(defense=defense):
                battle, rider, _, enemy = self.arena()
                if defense == "dodge":
                    enemy.dodge_charges = 1
                elif defense == "shield":
                    enemy.traits.append(PierceImmunityTrait().bind(enemy))
                    enemy.shields = 1
                with patch.object(enemy, "skill_non_damage_effects_blocked", return_value=defense == "effect"):
                    battle.perform_action(self.splash(rider))
                    self.settle(battle)
                self.assertEqual((oil_count(enemy), enemy.shields, enemy.dodge_charges), (0, 0, 0))

    def test_second_splash_can_be_evaded_and_failed_reaction_is_paid(self):
        for roll in (1, 2):
            with self.subTest(roll=roll):
                battle, rider, _, enemy = self.arena("elite_soldier")
                add_oil(battle, enemy, rider)
                mana = enemy.current_mana
                with patch.object(battle, "roll_die", return_value=roll) as die:
                    battle.perform_action(self.splash(rider))
                    self.assertIsNotNone(battle.pending_chain)
                    battle.perform_action(dict(type="chain_react", unit_id=enemy.unit_id,
                                               action_code="backstep_shot", x=1, y=2))
                    self.settle(battle)
                    die.assert_called_once()
                self.assertEqual(enemy.current_mana, mana - 0.5)
                self.assertEqual(enemy.get_skill("backstep_shot").uses_this_turn, 1)
                self.assertEqual(enemy.position, Position(3 if roll == 1 else 1, 2))
                self.assertEqual(oil_count(enemy), 2 if roll == 1 else 1)

    def test_failed_move_spends_only_declared_steps_and_next_segment_rolls_again(self):
        battle, rider, mount, enemy = self.arena()
        add_oil(battle, mount, enemy)
        action = dict(type="move", unit_id=mount.unit_id, x=4, y=2,
                      path=[dict(x=3, y=2), dict(x=4, y=2)])
        with patch.object(battle, "roll_die", side_effect=[1, 2]) as die:
            for x, remaining in [(2, 5), (4, 3)]:
                battle.perform_action(action)
                self.assertEqual((mount.position, rider.position), (Position(x, 2), Position(x, 2)))
                self.assertEqual(mount.remaining_normal_move_distance(battle), remaining)
            self.assertEqual(die.call_count, 2)

    def test_failed_attack_and_skill_use_resources_without_opening_chain(self):
        battle, rider, _, enemy = self.arena()
        for _ in range(2):
            add_oil(battle, rider, enemy)
        with patch.object(battle, "roll_die", return_value=2) as die:
            battle.perform_action(self.splash(rider))
            self.assertIsNone(battle.pending_chain)
            self.assertEqual((oil_count(enemy), rider.current_mana), (0, 2.5))
            self.assertEqual(rider.get_skill("oil_splash").uses_this_turn, 1)
            battle.perform_action(dict(type="attack", unit_id=rider.unit_id, target_unit_id=enemy.unit_id))
            self.assertEqual((rider.attacks_used, enemy.current_hp), (1, 1))
            self.assertIsNone(battle.pending_chain)
            self.assertEqual(die.call_count, 2)

    def test_party_keeps_normal_attack_then_separate_piercing_hits_and_one_drain(self):
        for points, shields in [(0, 0), (1, 0), (3, 0), (3, 4)]:
            with self.subTest(points=points, shields=shields):
                battle, rider, _, enemy = self.arena()
                rider.current_mana, enemy.shields = 1, shields
                hp, mana = enemy.current_hp, enemy.current_mana
                for _ in range(points):
                    add_oil(battle, enemy, rider)
                battle.perform_action(dict(type="skill", unit_id=rider.unit_id, skill_code="night_sky_party"))
                self.assertEqual(rider.get_skill("night_sky_party").cooldown_remaining, 3)
                self.assertTrue(rider.has_status("夜空派对"))
                battle.perform_action(dict(type="attack", unit_id=rider.unit_id, target_unit_id=enemy.unit_id))
                self.settle(battle)
                normal = int(not shields)
                damage = battle.damage_rule.calculate_damage(2, enemy.stat("defense"))
                self.assertAlmostEqual(enemy.current_hp, hp - (points + normal) * damage)
                self.assertEqual((enemy.shields, oil_count(enemy)), (0, 0))
                self.assertEqual((rider.current_mana, enemy.current_mana), (1 + normal, mana - normal))
                self.assertFalse(rider.has_status("夜空派对"))
                self.assertEqual(rider.stat("attack"), 2)

    def test_party_does_not_remove_oil_if_attack_misses_or_target_is_magic_immune(self):
        for dodge in (True, False):
            battle, rider, _, enemy = self.arena()
            enemy.dodge_charges, enemy.magic_immunity = int(dodge), not dodge
            add_oil(battle, enemy, rider)
            battle.perform_action(dict(type="skill", unit_id=rider.unit_id, skill_code="night_sky_party"))
            battle.perform_action(dict(type="attack", unit_id=rider.unit_id, target_unit_id=enemy.unit_id))
            self.settle(battle)
            self.assertFalse(rider.has_status("夜空派对"))
            self.assertEqual(oil_count(enemy), 1)
            self.assertEqual(enemy.current_hp, 1 if dodge else 0.875)

    def test_party_can_be_evaded_after_the_normal_hit(self):
        battle, rider, _, enemy = self.arena("elite_soldier")
        for _ in range(2):
            add_oil(battle, enemy, rider)
        battle.perform_action(dict(type="skill", unit_id=rider.unit_id, skill_code="night_sky_party"))
        battle.perform_action(dict(type="attack", unit_id=rider.unit_id, target_unit_id=enemy.unit_id))
        battle.perform_action(dict(type="chain_skip"))
        self.assertEqual(battle.pending_chain.queued_action.payload["effect_code"], "night_sky_party")
        self.assertEqual((enemy.current_hp, oil_count(enemy)), (0.5, 2))
        with patch.object(battle, "roll_die", return_value=3) as die:
            battle.perform_action(dict(type="chain_react", unit_id=enemy.unit_id,
                                       action_code="backstep_shot", x=1, y=2))
            self.settle(battle)
            die.assert_called_once()
        self.assertEqual((enemy.position, enemy.current_hp, oil_count(enemy)), (Position(1, 2), 0.5, 2))

    def test_gambler_sees_success_threshold_and_replay_only_spends_once(self):
        for roll, decision in ((1, "decline"), (2, "reroll")):
            battle, rider, _, enemy = self.arena("excel_r357")
            add_oil(battle, rider, enemy)
            with patch("random.randint", return_value=roll):
                battle.perform_action(dict(type="skill", unit_id=rider.unit_id, skill_code="night_sky_party"))
                self.assertEqual(battle.pending_damage_choice["kind"], "probability_reroll")
                self.assertEqual(choose_damage_choice_action(battle)["target_unit_id"], decision)
                battle.perform_action(dict(type="damage_choice", unit_id=enemy.unit_id, target_unit_id="decline"))
            skill = rider.get_skill("night_sky_party")
            self.assertEqual((skill.cooldown_remaining, skill.uses_this_battle), (3, 1))
            self.assertEqual(rider.has_status("夜空派对"), roll > 1)

    def test_ai_uses_splash_party_then_attacks_without_rolling_for_previews(self):
        battle, rider, _, enemy = self.arena()
        for expected in ("oil_splash", "night_sky_party", "attack"):
            with patch.object(battle, "roll_die", side_effect=AssertionError("AI rolled a live die")):
                action = choose_turn_action(battle, rider, "standard")
            self.assertEqual(action.get("skill_code", action["type"]), expected)
            battle.perform_action(action)
            self.settle(battle)
        self.assertEqual((oil_count(enemy), enemy.current_hp), (0, 0.75))

    def test_ai_avoids_guaranteed_failed_attempts(self):
        battle, rider, _, enemy = self.arena()
        for _ in range(6):
            add_oil(battle, rider, enemy)
        self.assertEqual(choose_turn_action(battle, rider, "standard")["type"], "end_turn")
        for picker in (simple_ai, tendency):
            with patch.object(ai_router, "_picker", return_value=picker):
                action, _ = ai_router.choose_turn_bundle_action(battle, [rider], "standard")
                self.assertEqual(action["type"], "end_turn")
