"""R208 living-equipment declaration, payment, return and AI choices."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import DamageContext, Position
from wujiang.tactical.heroes.registry import create_battle
from wujiang.tactical.rooms.ai import build_skill_candidates, difficulty_profile
from wujiang.tactical.rooms.simple_ai import _skill_from_preview as simple_skill
from wujiang.tactical.rooms.tendency.decide import _skill_payload as tendency_skill


class R208Completion(unittest.TestCase):
    @staticmethod
    def board(*, allied_host=False):
        roster1 = ["excel_r208", "excel_r031"] if allied_host else "excel_r208"
        roster2 = "excel_r067" if allied_host else "excel_r031"
        with mock.patch("wujiang.tactical.heroes.registry.opening_player_for_units", return_value=1):
            battle = create_battle(roster1, roster2)
        ed = next(unit for unit in battle.player_units(1) if unit.hero_code == "excel_r208")
        host = next(unit for unit in battle.all_units() if unit.hero_code == "excel_r031")
        ed.position, host.position = Position(3, 3), Position(4, 3)
        for unit in battle.all_units():
            if unit not in (ed, host):
                unit.position = Position(8, 8)
        battle.configure_turn_order([unit.unit_id for unit in battle.all_units()])
        battle.start_current_turn()
        return battle, ed, host

    @staticmethod
    def attach(battle, ed, host):
        battle.perform_action({"type": "skill", "unit_id": ed.unit_id,
                               "skill_code": "ed_possess", "target_unit_id": host.unit_id})

    def test_possess_is_nondamaging_and_nonoccupying(self):
        battle, ed, host = self.board()
        before = host.current_hp
        self.attach(battle, ed, host)
        self.assertEqual(host.current_hp, before)
        self.assertEqual(ed.attached_to_unit_id, host.unit_id)
        self.assertIsNotNone(host.get_status("埃德附体宿主"))
        self.assertFalse(battle.blocks_position_for(ed, mover=host))
        self.assertFalse(battle.unit_can_be_selected(ed, actor=host)[0])
        self.assertIsNone(battle.pending_chain)
        self.assertFalse(ed.get_skill("ed_detach").can_use(battle, ed)[0])

    def test_shield_blocks_hostile_possession_and_ally_can_be_host(self):
        battle, ed, host = self.board()
        host.shields = 1
        self.attach(battle, ed, host)
        self.assertIsNone(ed.get_status("埃德附体"))
        self.assertEqual(host.total_shields(), 0)
        battle, ed, host = self.board(allied_host=True)
        self.attach(battle, ed, host)
        self.assertEqual(ed.attached_to_unit_id, host.unit_id)

    def test_equipped_ed_is_not_an_area_damage_recipient(self):
        battle, ed, host = self.board()
        self.attach(battle, ed, host)
        before = ed.current_hp
        battle.resolve_damage(DamageContext(source=host, target=ed, raw_damage=1,
                                            attack_power=0, is_skill=True,
                                            action_name="范围技能"))
        self.assertEqual(ed.current_hp, before)

    def test_host_paid_skill_coin_heads_halves_host_hp_and_grows_ed(self):
        battle, ed, host = self.board()
        host.max_health = host.current_hp = 10
        self.attach(battle, ed, host)
        before_mana = host.current_mana
        with mock.patch.object(battle, "roll_chance", return_value=True):
            host.get_skill("shensu").prepay_resources(battle, host, {})
        self.assertEqual(host.current_mana, before_mana)
        self.assertEqual(host.current_hp, 5)
        self.assertEqual([ed.stat(name) for name in ("attack", "defense", "speed")], [2, 2, 2])

    def test_host_paid_skill_coin_tails_only_spends_mana(self):
        battle, ed, host = self.board()
        host.max_health = host.current_hp = 10
        self.attach(battle, ed, host)
        before_mana = host.current_mana
        with mock.patch.object(battle, "roll_chance", return_value=False):
            host.get_skill("shensu").prepay_resources(battle, host, {})
        self.assertEqual(host.current_mana, before_mana - 1)
        self.assertEqual(host.current_hp, 10)
        self.assertEqual(ed.stat("attack"), 1)

    def test_formal_host_skill_rolls_once_after_attachment(self):
        battle, ed, host = self.board()
        host.max_health = host.current_hp = 10
        self.attach(battle, ed, host)
        battle.perform_action({"type": "end_turn"})
        self.assertIs(battle.current_turn_unit(), host)
        before_mana = host.current_mana
        with mock.patch.object(battle, "roll_chance", return_value=True) as coin:
            battle.perform_action({"type": "skill", "unit_id": host.unit_id,
                                   "skill_code": "shensu"})
        self.assertEqual(coin.call_count, 1)
        self.assertEqual(host.current_mana, before_mana)
        self.assertEqual(host.current_hp, 5)
        self.assertEqual(ed.stat("attack"), 2)

    def test_detach_next_owner_turn_and_no_repossession_same_turn(self):
        battle, ed, host = self.board()
        self.attach(battle, ed, host)
        for _ in range(5):
            battle.perform_action({"type": "end_turn"})
            if battle.current_turn_unit() is ed:
                break
        self.assertIs(battle.current_turn_unit(), ed)
        detach = ed.get_skill("ed_detach")
        landing = Position(5, 3)
        self.assertIn(landing, detach.destinations(battle, ed))
        battle.perform_action({"type": "skill", "unit_id": ed.unit_id,
                               "skill_code": "ed_detach", "x": landing.x, "y": landing.y})
        self.assertEqual(ed.position, landing)
        self.assertIsNone(ed.get_status("埃德附体"))
        self.assertIsNone(host.get_status("埃德附体宿主"))
        self.assertTrue(ed.can_take_turn_actions(battle))
        self.assertFalse(ed.get_skill("ed_possess").can_use(battle, ed)[0])

    def test_host_destruction_releases_ed_at_nearest_legal_cell(self):
        battle, ed, host = self.board()
        self.attach(battle, ed, host)
        host.alive = False
        host.current_hp = 0
        battle.cleanup_dead_units()
        self.assertIsNone(ed.get_status("埃德附体"))
        self.assertFalse(ed.banished)
        self.assertEqual(ed.position, Position(4, 3))

    def test_player_preview_and_three_ai_routes(self):
        battle, ed, host = self.board(allied_host=True)
        possess = ed.get_skill("ed_possess")
        action = next(item for item in battle.action_snapshot_for(ed)["actions"]
                      if item.get("code") == possess.code)
        self.assertIn(host.unit_id, action["preview"]["target_unit_ids"])
        standard = build_skill_candidates(battle, ed, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, ed, action),
                        tendency_skill(battle, ed, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(possess.can_use(battle, ed, payload)[0])
                battle.build_queued_action(payload)

    def test_detach_preview_and_three_ai_routes(self):
        battle, ed, host = self.board()
        self.attach(battle, ed, host)
        for _ in range(5):
            battle.perform_action({"type": "end_turn"})
            if battle.current_turn_unit() is ed:
                break
        detach = ed.get_skill("ed_detach")
        action = next(item for item in battle.action_snapshot_for(ed)["actions"]
                      if item.get("code") == detach.code)
        self.assertEqual({Position(**cell) for cell in action["preview"]["cells"]},
                         set(detach.destinations(battle, ed)))
        standard = build_skill_candidates(battle, ed, action,
                                          difficulty_profile("standard"), instant_only=False)
        self.assertTrue(standard)
        for payload in (max(standard, key=lambda candidate: candidate.score).payload,
                        simple_skill(battle, ed, action),
                        tendency_skill(battle, ed, action)):
            with self.subTest(payload=payload):
                self.assertIsNotNone(payload)
                self.assertTrue(detach.can_use(battle, ed, payload)[0])
                battle.build_queued_action(payload)


if __name__ == "__main__":
    unittest.main()
