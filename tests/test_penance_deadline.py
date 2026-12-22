"""R380 penance checks the marked unit's damage through its own turn end."""

import unittest

from wujiang.tactical.engine.core import Battle, DamageContext, Position, StatusEffect
from wujiang.tactical.heroes.registry import create_hero


class PenanceDeadlineTests(unittest.TestCase):
    def arena(self, *pieces):
        self.battle = Battle(width=12, height=12)
        units = []
        for code, side, x, y in pieces:
            unit = create_hero(code, side)
            self.battle.add_unit(unit, Position(x, y))
            unit.max_health = unit.current_hp = 10
            units.append(unit)
        self.battle.configure_turn_order([unit.unit_id for unit in units])
        self.battle.start_battle()
        return units

    def play(self, action, **payload):
        self.battle.perform_action({"type": action, **payload})
        while self.battle.pending_chain is not None:
            self.battle.perform_action({"type": "chain_skip"})

    def mark(self, penitent, victim):
        self.play("attack", unit_id=penitent.unit_id, target_unit_id=victim.unit_id)
        self.assertTrue(victim.has_status("忏悔待决"))
        hp = victim.current_hp
        self.play("end_turn")
        self.assertEqual(victim.current_hp, hp)
        return hp

    def test_other_hero_cannot_spend_the_deadline_or_do_the_damage_for_the_victim(self):
        penitent, teammate, victim = self.arena(
            ("excel_r380", 1, 5, 5), ("elite_soldier", 2, 5, 6), ("elite_soldier", 2, 6, 5))
        hp = self.mark(penitent, victim)
        self.assertIs(self.battle.current_turn_unit(), teammate)
        self.play("attack", unit_id=teammate.unit_id, target_unit_id=penitent.unit_id)
        self.assertLess(penitent.current_hp, 10)
        self.play("end_turn")
        self.assertIs(self.battle.current_turn_unit(), victim)
        self.assertTrue(victim.has_status("忏悔待决"))
        self.assertEqual(victim.current_hp, hp)
        self.play("end_turn")
        self.assertEqual(victim.current_hp, hp - 0.5)
        self.assertFalse(victim.has_status("忏悔待决"))

    def test_damage_to_penitent_teammate_counts_only_after_hp_loss(self):
        for shielded in (False, True):
            with self.subTest(shielded=shielded):
                penitent, victim, ally = self.arena(
                    ("excel_r380", 1, 5, 5), ("elite_soldier", 2, 6, 5), ("bard", 1, 7, 5))
                hp = self.mark(penitent, victim)
                ally.shields = int(shielded)
                self.play("attack", unit_id=victim.unit_id, target_unit_id=ally.unit_id)
                self.assertEqual(ally.current_hp < 10, not shielded)
                self.assertEqual(ally.total_shields(), 0)
                self.assertEqual(victim.current_hp, hp)
                self.play("end_turn")
                self.assertEqual(victim.current_hp, hp - (0.5 if shielded else 0))
                self.assertFalse(victim.has_status("忏悔待决"))

    def test_real_counter_before_the_marked_units_turn_does_not_count(self):
        penitent, attacker, victim = self.arena(
            ("excel_r380", 1, 5, 5), ("bard", 1, 6, 6), ("excel_r206", 2, 6, 5))
        self.mark(penitent, victim)
        self.battle.perform_action({"type": "attack", "unit_id": attacker.unit_id,
                                    "target_unit_id": victim.unit_id})
        self.play("chain_react", unit_id=victim.unit_id, action_code="boxer_block_counter")
        self.assertLess(attacker.current_hp, 10)
        hp = victim.current_hp
        self.play("end_turn")
        self.assertIs(self.battle.current_turn_unit(), victim)
        self.assertEqual(victim.current_hp, hp)
        self.play("end_turn")
        self.assertEqual(victim.current_hp, hp - 0.5)
        self.assertFalse(victim.has_status("忏悔待决"))

    def test_turn_start_damage_counts_even_if_its_status_was_added_first(self):
        penitent, victim = self.arena(("excel_r380", 1, 5, 5), ("elite_soldier", 2, 6, 5))

        class OpeningHit(StatusEffect):
            def on_owner_turn_start(self, battle):
                battle.resolve_damage(DamageContext(source=self.owner, target=penitent,
                                                   attack_power=0, raw_damage=0.25,
                                                   is_skill=True, action_name=self.name))

        victim.add_status(OpeningHit("回合开始伤害"), source=victim)
        hp = self.mark(penitent, victim)
        self.assertEqual(penitent.current_hp, 9.75)
        self.play("end_turn")
        self.assertEqual(victim.current_hp, hp)
        self.assertFalse(victim.has_status("忏悔待决"))

    def test_fire_cover_turn_end_damage_counts_in_both_status_orders(self):
        for cover_first in (True, False):
            with self.subTest(cover_first=cover_first):
                caster = ("excel_r380", 1, 5, 5)
                spirit = ("excel_r370", 2, 6, 5)
                if cover_first:
                    victim, penitent = self.arena(spirit, caster)
                    self.play("skill", unit_id=victim.unit_id, skill_code="spirit_fire_cover")
                    self.play("end_turn")
                else:
                    penitent, victim = self.arena(caster, spirit)
                hp = self.mark(penitent, victim)
                if not cover_first:
                    self.play("skill", unit_id=victim.unit_id, skill_code="spirit_fire_cover")
                before = penitent.current_hp
                self.play("end_turn")
                self.assertLess(penitent.current_hp, before)
                self.assertEqual(victim.current_hp, hp)
                self.assertFalse(victim.has_status("忏悔待决"))

    def test_waits_for_flame_aura_chain_and_uses_its_actual_result(self):
        for light_wall in (False, True):
            with self.subTest(light_wall=light_wall):
                penitent, victim = self.arena(("excel_r380", 1, 5, 5), ("excel_r287", 2, 7, 5))
                hp = self.mark(penitent, victim)
                self.play("move", unit_id=victim.unit_id, x=6, y=5)
                self.battle.perform_action({"type": "end_turn"})
                chain = self.battle.pending_chain
                self.assertIsNotNone(chain)
                self.assertEqual(chain.queued_action.display_name, "炎人周围灼烧")
                self.assertEqual(chain.current_unit_id(), penitent.unit_id)
                self.assertEqual(victim.current_hp, hp)
                if light_wall:
                    self.play("chain_react", unit_id=penitent.unit_id, action_code="light_wall",
                              target_unit_ids=[penitent.unit_id])
                else:
                    self.play("chain_skip")
                self.assertIs(self.battle.current_turn_unit(), penitent)
                self.assertEqual(penitent.current_hp < 10, not light_wall)
                self.assertEqual(victim.current_hp, hp - (0.5 if light_wall else 0))
                self.assertFalse(victim.has_status("忏悔待决"))
