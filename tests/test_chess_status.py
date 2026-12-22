"""Public, read-only status details on the lightweight auto chess board."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, DamageContext, Position, StatusEffect
from wujiang.tactical.heroes.common import FlagStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.autochess import battle_observer_snapshot
from wujiang.tactical.rooms.equipment_effects import EquipmentStatus
from wujiang.tactical.rooms.synergy import SynergyStatus
from wujiang.tactical.rooms.synergy_effects import SynergyLittleDemon


class ChessStatusTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle(width=10, height=10)
        self.target = create_hero("ellie", 1)
        self.source = create_hero("bard", 2)
        self.battle.add_unit(self.target, Position(2, 3))
        self.battle.add_unit(self.source, Position(5, 3))

    def target_frame(self):
        units = battle_observer_snapshot(self.battle)["units"]
        return next(unit for unit in units if unit["id"] == self.target.unit_id)

    def test_sparse_details_are_detached_and_expire_without_mutating_old_frames(self):
        self.assertNotIn("status_effects", self.target_frame())
        status = FlagStatus("冰冻", "cannot_move", description="无法移动", duration=2)
        self.target.add_status(status, source=self.source)

        frame = self.target_frame()
        self.assertEqual(frame["statuses"], ["无法移动"])
        self.assertIn("无法移动", frame["restrictions"])
        effects = frame["status_effects"]
        self.assertEqual(len(effects), 1)
        effect = effects[0]
        self.assertEqual(effect["name"], "冰冻")
        self.assertEqual(effect["description"], "无法移动")
        self.assertIn("cannot_move", effect["flags"])
        self.assertEqual(effect["duration"], 2)
        self.assertTrue(effect["duration_text"])
        self.assertEqual(effect["source_unit_id"], self.source.unit_id)
        self.assertEqual(effect["source_unit_name"], self.source.name)
        self.assertEqual(json.loads(json.dumps(effects)), effects)

        status.duration = 1
        self.assertEqual(self.target_frame()["status_effects"][0]["duration"], 1)
        self.target.remove_status(status, self.battle)
        self.assertNotIn("status_effects", self.target_frame())
        self.assertEqual(effect["duration"], 2)

    def test_banished_body_and_its_identity_are_excluded(self):
        self.target.add_status(FlagStatus("缄默", "cannot_use_skills", duration=1), source=self.source)
        self.source.add_status(StatusEffect("未公开状态", "未公开说明"))
        self.source.banished = True
        units = battle_observer_snapshot(self.battle)["units"]
        self.assertEqual([unit["id"] for unit in units], [self.target.unit_id])
        effect = units[0]["status_effects"][0]
        self.assertEqual(effect["name"], "缄默")
        self.assertNotIn("source_unit_id", effect)
        self.assertNotIn("source_unit_name", effect)
        self.assertNotIn(self.source.name, json.dumps(units, ensure_ascii=False))

    def test_equipment_and_synergy_bodies_stay_out_of_status_details(self):
        synergy = SynergyStatus("role", "勇者", 1)
        self.target.add_status(synergy)
        self.target.add_status(EquipmentStatus("布手套", "属性", "装备说明"))
        frame = self.target_frame()
        self.assertNotIn("status_effects", frame)
        self.assertEqual(frame["synergy_lines"], [synergy.description])
        self.assertEqual(frame["statuses"], [])
        for index in range(10):
            self.target.add_status(StatusEffect(f"效果{index}", f"说明{index}"))
        frame = self.target_frame()
        self.assertEqual(frame["statuses"], [f"说明{index}" for index in range(2, 10)])
        self.assertCountEqual([item["name"] for item in frame["status_effects"]],
                              [f"效果{index}" for index in range(10)])

    def test_legacy_saved_synergy_and_status_can_be_observed_without_rewriting_them(self):
        synergy = SynergyStatus("role", "勇者", 1)
        self.target.add_status(synergy)
        del synergy.pierce
        status = StatusEffect("流血", "持续伤害")
        self.target.add_status(status)
        self.assertNotIn("_public_status_origin", vars(status))
        frame = self.target_frame()
        self.assertEqual(frame["synergy_lines"], [synergy.description])
        self.assertEqual(frame["status_effects"][0]["name"], "流血")
        self.assertEqual(frame["status_effects"][0]["source"], "")
        self.assertNotIn("pierce", vars(synergy))
        self.assertNotIn("_public_status_origin", vars(status))

    def test_badge_counts_are_omitted_when_spent(self):
        self.target.add_temporary_shields(2)
        self.target.dodge_charges = 3
        frame = self.target_frame()
        self.assertEqual(frame["total_shields"], 2)
        self.assertEqual(frame["dodge_charges"], 3)
        self.assertCountEqual([row["flags"] for row in frame["status_effects"]],
                              [["total_shields"], ["dodge_charges"]])
        self.target.clear_end_of_turn_shields()
        self.target.dodge_charges = 0
        frame = self.target_frame()
        for key in ("status_effects", "total_shields", "dodge_charges"):
            self.assertNotIn(key, frame)

    def test_triggered_effects_show_their_actual_equipment_or_synergy_source(self):
        helmet = EquipmentStatus("机械头盔", "属性", "禁足")
        ice = SynergyStatus("attribute", "冰", 1)
        self.source.add_status(helmet)
        self.source.add_status(ice)
        helmet.on_owner_turn_start(self.battle)
        ice.on_after_damage(self.battle, DamageContext(self.source, self.target, 1, False, "普攻"))

        effects = {row["source_kind"]: row for row in self.target_frame()["status_effects"]}
        self.assertEqual(set(effects), {"equipment", "synergy"})
        self.assertIn("机械头盔", effects["equipment"]["source"])
        self.assertIn("cannot_move", effects["equipment"]["flags"])
        self.assertIn("冰", effects["synergy"]["source"])
        for effect in effects.values():
            self.assertEqual(effect["source_unit_id"], self.source.unit_id)

    def test_summoned_demon_attributes_armor_break_to_its_trait(self):
        demon = SynergyLittleDemon(2)
        self.battle.add_unit(demon, Position(3, 3))
        self.target.base_stats.defense = 3
        ctx = DamageContext(demon, self.target, 1, False, "普攻")
        trait = next(item for item in demon.traits if item.name == "小魔破守")
        trait.on_basic_attack_finished(self.battle, demon, {}, [ctx], False)
        effect = self.target_frame()["status_effects"][0]
        self.assertEqual(effect["source_unit_id"], demon.unit_id)
        self.assertEqual(effect["source_kind"], "trait")
        self.assertIn(trait.name, effect["source"])
