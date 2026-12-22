"""Point balances are public UI data, separate from the ordinary mana pool."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.engine.mana_point_display import mana_point_display
from wujiang.tactical.heroes.common import ChantSkill
from wujiang.tactical.heroes.registry import create_hero


class ManaPointDisplayTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle(width=12, height=12)

    def test_ordinary_mana_and_a_grant_to_another_unit_are_not_personal_points(self):
        unit = create_hero("elite_soldier", 1)
        unit.skills.append(ChantSkill().bind(unit))
        self.assertIsNone(mana_point_display(unit, self.battle))
        unit.gain_mana_points(2)
        row = mana_point_display(unit, self.battle)
        self.assertEqual(row["value"], 2)
        self.assertNotIn("source", row)
        self.assertNotIn("limit", row)

    def test_growth_cost_stays_visible_at_zero_and_never_spends_mana(self):
        unit = create_hero("excel_r045", 1)
        self.battle.add_unit(unit, Position(4, 4))
        mana = unit.current_mana
        for points in (0, 2, 0):
            unit.mana_points = points
            public = unit.to_public_dict(self.battle)
            rows = [row for row in public["status_effects"]
                    if row.get("counter", {}).get("name") == "魔力点"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["counter"], dict(name="魔力点", short="魔点", value=points))
            self.assertEqual("特性1", rows[0]["source"])
            self.assertIn("「巨大化」消耗 2 点", rows[0]["description"])
            self.assertIn("回血", rows[0]["description"])
            self.assertEqual(unit.current_mana, mana)
            self.assertEqual(unit.mana_points, points)

    def test_only_real_capacity_is_a_limit(self):
        for code, limit in [("excel_r022", 3), ("excel_r029", 5), ("excel_r030", 6)]:
            with self.subTest(code=code):
                unit = create_hero(code, 1)
                unit.gain_mana_points(20)
                row = mana_point_display(unit, self.battle)
                self.assertEqual((row["value"], row["limit"]), (limit, limit))
        for code, threshold in [("blood_eater", 8), ("excel_r363", 3)]:
            with self.subTest(code=code):
                row = mana_point_display(create_hero(code, 1), self.battle)
                self.assertIn(f"{threshold} 点", row["description"])
                self.assertNotIn("limit", row)
        blood = create_hero("blood_eater", 1)
        blood.mana_points = 8
        blood.gain_mana_points(2)
        row = mana_point_display(blood, self.battle)
        self.assertIn("噬血最多积至 8 点", row["description"])
        self.assertEqual(row["value"], blood.mana_points)
        self.assertNotIn("limit", row)

    def test_custom_cost_and_variable_consumption(self):
        for code, terms in [
            ("excel_r022", ("模仿", "1 点")), ("excel_r029", ("致命之弓", "清空")),
            ("excel_r039", ("欺骗空间", "1 点")), ("excel_r049", ("起源爆发", "全部")),
            ("excel_r138", ("无极落霞轮回", "2 点")), ("excel_r293", ("风鹰", "夜叉")),
        ]:
            with self.subTest(code=code):
                row = mana_point_display(create_hero(code, 1), self.battle)
                for term in terms:
                    self.assertIn(term, row["description"])

    def test_multiple_costs_fractional_balance_and_hidden_components(self):
        unit = create_hero("excel_r040", 1)
        unit.mana_points = 1.75
        unit.get_skill("clockwork").hidden = True
        unit.get_skill("barbed_spines").hidden = True
        row = mana_point_display(unit, self.battle)
        self.assertEqual(row["value"], 1.75)
        self.assertNotIn("source", row)
        self.assertNotIn("倒刺", row["description"])
        self.assertIn("「脉冲」消耗 3 点", row["description"])
        self.assertIn("「MK2」消耗 10 点", row["description"])
        self.assertNotIn("limit", row)
