"""R276 forced-skill declaration and victim-chosen direction."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Position
from wujiang.tactical.heroes.registry import create_battle, list_heroes
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.ai import choose_damage_choice_action as standard_choice
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.simple_ai import choose_damage_choice_action as simple_choice
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill
from wujiang.tactical.rooms.tendency.decide import choose_damage_choice_action as tendency_choice


class R276TrickPartial(unittest.TestCase):
    @staticmethod
    def board():
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle("excel_r276", "excel_r289")
        actor = next(iter(battle.player_units(1)))
        victim = next(iter(battle.player_units(2)))
        actor.position, victim.position = Position(3, 3), Position(4, 3)
        battle.configure_turn_order([actor.unit_id, victim.unit_id])
        battle.start_current_turn()
        return battle, actor, victim

    @staticmethod
    def settle(battle):
        for _ in range(30):
            if battle.pending_chain is None and not battle.pending_followup_actions:
                return
            if battle.pending_chain is not None:
                battle.perform_action({"type": "chain_skip"})
            else:
                battle.advance_followup_actions()
        raise AssertionError("Forced-skill chain did not settle")

    def test_exact_public_skill_preview_and_forced_paid_cost(self):
        battle, actor, victim = self.board()
        trick = actor.get_skill("goblin_trick")
        self.assertTrue(any(item["code"] == "excel_r276" for item in list_heroes()))
        choices = [(target, inner) for target, inner, _ in trick.choices(battle, actor)
                   if inner.get("skill_code") == "meteor_swallow"
                   and inner.get("choice_code") == "paid"]
        self.assertTrue(choices)
        target, inner = choices[0]
        self.assertIs(target, victim)
        self.assertEqual(actor.unit_id, inner["target_unit_id"])
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == trick.code)
        self.assertIn(victim.unit_id, action["preview"]["target_unit_ids"])
        before_mana = victim.current_mana
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": trick.code,
                               "target_unit_id": victim.unit_id,
                               "option_code": trick.option_code(inner)})
        self.settle(battle)
        self.assertEqual(victim.current_mana, before_mana - 1)
        self.assertEqual(victim.get_skill("meteor_swallow").uses_this_battle, 1)

    def test_victim_selects_pattern_direction_after_caster_selects_anchor(self):
        battle, actor, victim = self.board()
        trick = actor.get_skill("goblin_trick")
        base = next(inner for target, inner, _ in trick.choices(battle, actor)
                    if target is victim and inner.get("skill_code") == "pierce"
                    and inner.get("cells") == [actor.position.to_dict()])
        variants = trick._variants(battle, actor, victim, base)
        self.assertGreater(len(variants), 1)
        battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": trick.code,
                               "target_unit_id": victim.unit_id,
                               "option_code": trick.option_code(base)})
        for _ in range(12):
            if battle.pending_damage_choice is not None:
                break
            if battle.pending_chain is None:
                break
            battle.perform_action({"type": "chain_skip"})
        prompt = battle.pending_damage_choice
        self.assertIsNotNone(prompt, (battle.logs[-8:], battle.pending_followup_actions))
        self.assertEqual((prompt["kind"], prompt["unit_id"]),
                         ("required_direction", victim.unit_id))
        self.assertEqual(set(prompt["options"]), set(variants))
        battle.perform_action({"type": "damage_choice", "unit_id": victim.unit_id,
                               "target_unit_id": prompt["options"][0]})
        self.settle(battle)
        self.assertEqual(victim.get_skill("pierce").uses_this_battle, 1)

    def test_three_ai_routes_offer_formally_legal_trick_payloads(self):
        battle, actor, victim = self.board()
        action = next(item for item in battle.action_snapshot_for(actor)["actions"]
                      if item.get("code") == "goblin_trick")
        standard = build_skill_candidates(battle, actor, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        payloads = [max(standard, key=lambda item: item.score).payload,
                    simple_skill(battle, actor, action),
                    tendency_skill(battle, actor, action)]
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertEqual(payload["skill_code"], "goblin_trick")
                self.assertTrue(actor.get_skill("goblin_trick").can_use(battle, actor, payload)[0])
                battle.build_queued_action(payload)

    def test_three_ai_routes_choose_victims_direction(self):
        for route in (standard_choice, simple_choice, tendency_choice):
            with self.subTest(route=route.__module__):
                battle, actor, victim = self.board()
                trick = actor.get_skill("goblin_trick")
                base = next(inner for target, inner, _ in trick.choices(battle, actor)
                            if target is victim and inner.get("skill_code") == "pierce"
                            and inner.get("cells") == [actor.position.to_dict()])
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": trick.code, "target_unit_id": victim.unit_id,
                                       "option_code": trick.option_code(base)})
                for _ in range(12):
                    if battle.pending_damage_choice is not None:
                        break
                    battle.perform_action({"type": "chain_skip"})
                prompt = battle.pending_damage_choice
                self.assertIsNotNone(prompt)
                decision = route(battle)
                self.assertIn(decision["target_unit_id"], prompt["options"])
                battle.perform_action(decision)
                self.settle(battle)

    def test_trick_pierces_shield_and_ignores_magic_immunity_but_dodge_still_works(self):
        for dodge in (0, 1):
            with self.subTest(dodge=dodge):
                battle, actor, victim = self.board()
                victim.magic_immunity = True
                victim.shields = 1
                victim.dodge_charges = dodge
                trick = actor.get_skill("goblin_trick")
                base = next(inner for target, inner, _ in trick.choices(battle, actor)
                            if target is victim and inner.get("skill_code") == "meteor_swallow"
                            and inner.get("choice_code") == "paid")
                battle.perform_action({"type": "skill", "unit_id": actor.unit_id,
                                       "skill_code": trick.code, "target_unit_id": victim.unit_id,
                                       "option_code": trick.option_code(base)})
                self.settle(battle)
                self.assertEqual(victim.total_shields(), 0)
                self.assertEqual(victim.dodge_charges, 0)
                self.assertEqual(victim.get_skill("meteor_swallow").uses_this_battle,
                                 0 if dodge else 1)


if __name__ == "__main__":
    unittest.main()
