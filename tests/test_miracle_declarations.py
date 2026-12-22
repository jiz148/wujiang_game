"""R146 locks each source at formal declaration, before any defenses resolve."""

import unittest

from wujiang.tactical.engine.core import ActionError, Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms import ai, simple_ai
from wujiang.tactical.rooms.tendency import decide


class MiracleDeclarationTests(unittest.TestCase):
    def board(self, code, *, mage_first=False):
        battle = Battle(width=12, height=12)
        actor, mage = create_hero(code, 1), create_hero("excel_r146", 2)
        battle.add_unit(actor, Position(3, 4))
        battle.add_unit(mage, Position(4, 4))
        order = [actor.unit_id, mage.unit_id]
        battle.configure_turn_order(order[::-1] if mage_first else order)
        battle.start_battle()
        actor.base_stats.attack = 6
        mage.max_health = mage.current_hp = 10
        self.assertIs(battle.current_turn_unit(), mage if mage_first else actor)
        return battle, actor, mage

    def settle(self, battle):
        while battle.pending_chain:
            battle.perform_action({"type": "chain_skip"})

    def wall(self, battle, actor, mage, **action):
        hp = mage.current_hp
        battle.perform_action({"type": "attack", "unit_id": actor.unit_id,
                               "target_unit_id": mage.unit_id, **action})
        self.assertEqual(battle.pending_chain.current_unit_id(), mage.unit_id)
        self.assertFalse(battle.attack_target_allowed(actor, mage)[0])
        battle.perform_action({"type": "chain_react", "unit_id": mage.unit_id,
                               "action_code": "light_wall", "target_unit_ids": [mage.unit_id]})
        self.settle(battle)
        self.assertEqual(mage.current_hp, hp)

    def test_blocked_attack_denies_direct_skill_before_any_cost(self):
        for code, name in (("dark_human", "paralyzing_glove"), ("excel_r268", "mermaid_fork"),
                           ("excel_r284", "python_big_fang"), ("excel_r088", "moon_missile_needle")):
            with self.subTest(code=code):
                battle, actor, mage = self.board(code)
                skill = actor.get_skill(name)
                cast = dict(type="skill", unit_id=actor.unit_id, skill_code=name, target_unit_id=mage.unit_id)
                self.assertIn(mage.unit_id, battle.build_queued_action(cast).target_unit_ids)
                self.assertTrue(battle.attack_target_allowed(actor, mage)[0])
                self.wall(battle, actor, mage)
                before = actor.current_mana, skill.uses_this_turn, skill.uses_this_battle
                entry = battle.skill_action_entry(actor, skill)
                self.assertNotIn(mage.unit_id, entry["preview"]["target_unit_ids"])
                self.assertNotIn(mage.position.to_dict(), entry["preview"]["cells"])
                self.assertFalse(ai.payload_is_legal(battle, cast))
                self.assertFalse(ai.skill_payloads_for_action(battle, actor, entry))
                if name == "mermaid_fork":
                    self.assertIsNone(simple_ai._skill_from_preview(battle, actor, entry))
                    self.assertIsNone(decide._skill_payload(battle, actor, entry))
                with self.assertRaisesRegex(ActionError, "目标特性2"):
                    battle.perform_action(cast)
                self.assertEqual((actor.current_mana, skill.uses_this_turn, skill.uses_this_battle), before)
                self.assertEqual(mage.current_hp, 10)

    def test_blocked_skill_prevents_attack_only_for_that_source_and_turn(self):
        battle, actor, mage = self.board("excel_r131")
        self.wall(battle, actor, mage, type="skill", skill_code="searing_arrow")
        self.assertNotIn(mage.unit_id, battle.basic_attack_target_ids_for_payload(actor))
        with self.assertRaisesRegex(ActionError, "本回合"):
            battle.perform_action(dict(type="attack", unit_id=actor.unit_id, target_unit_id=mage.unit_id))
        other = create_hero("elite_soldier", 1)
        battle.add_unit(other, Position(4, 3))
        self.assertTrue(battle.attack_target_allowed(other, mage)[0])
        battle.turn_number += 1
        self.assertTrue(battle.attack_target_allowed(actor, mage)[0])

    def test_pierce_needs_another_recipient_and_does_not_hurt_the_mage(self):
        battle, actor, mage = self.board("n")
        self.wall(battle, actor, mage)
        cells = [dict(x=x, y=4) for x in (4, 5)]
        cast = dict(type="skill", unit_id=actor.unit_id, skill_code="pierce", cells=cells)
        mana = actor.current_mana
        with self.assertRaisesRegex(ActionError, "目标特性2"):
            battle.perform_action(cast)
        self.assertEqual(actor.current_mana, mana)
        self.assertNotIn(cells, battle.skill_action_entry(actor, actor.get_skill("pierce"))["preview"]["selection"]["patterns"])
        other = create_hero("elite_soldier", 2)
        battle.add_unit(other, Position(5, 4))
        other.current_hp = other.max_health = 10
        battle.perform_action(cast)
        self.settle(battle)
        self.assertEqual(mage.current_hp, 10)
        self.assertLess(other.current_hp, 10)

    def test_nondamaging_skills_are_still_legal_in_both_orders(self):
        battle, actor, mage = self.board("excel_r146")
        shift = dict(type="skill", unit_id=actor.unit_id, skill_code="wavelength_conversion",
                     target_unit_id=mage.unit_id, option_code="attack:speed")
        battle.perform_action(shift)
        self.settle(battle)
        self.assertTrue(battle.attack_target_allowed(actor, mage)[0])
        self.wall(battle, actor, mage)
        purify = dict(type="skill", unit_id=actor.unit_id, skill_code="miracle_purification",
                      target_unit_id=mage.unit_id)
        self.assertIn(mage.unit_id, battle.build_queued_action(purify).target_unit_ids)

    def test_one_declaration_keeps_all_its_damage_segments(self):
        from wujiang.tactical.heroes.moon_spirit import MoonSpiritAttackTrait

        battle, actor, mage = self.board("excel_r168")
        gauge = next(t for t in actor.traits if isinstance(t, MoonSpiritAttackTrait))
        gauge.arcana_points = 3
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="moon_arcana",
                                   target_unit_id=mage.unit_id))
        self.settle(battle)
        damage = battle.damage_rule.calculate_damage(actor.stat("attack"), mage.stat("defense"))
        self.assertEqual(mage.current_hp, 10 - 3 * damage)
        self.assertFalse(battle.attack_target_allowed(actor, mage)[0])

    def test_reaction_registers_only_actual_area_recipients(self):
        for start in (4, 0):
            with self.subTest(start=start):
                battle, actor, mage = self.board("n", mage_first=True)
                actor.mana_points = 3
                battle.perform_action(dict(type="attack", unit_id=mage.unit_id, target_unit_id=actor.unit_id))
                cells = [dict(x=x, y=y) for x in range(start, start+3) for y in (3, 4, 5)]
                battle.perform_action(dict(type="chain_react", unit_id=actor.unit_id,
                                           action_code="magnetic_wave", cells=cells))
                self.settle(battle)
                self.assertEqual(mage.current_hp < 10, start == 4)
                self.assertEqual(battle.attack_target_allowed(actor, mage)[0], start != 4)
