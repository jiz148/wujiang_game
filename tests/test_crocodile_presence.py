"""R309 shows live restrictions, not its internal entry listener."""

import unittest

from wujiang.tactical.engine.core import Battle, BattleFieldEffect, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.rooms.autochess import battle_observer_snapshot


class CrocodilePresenceTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle(width=12, height=12)
        self.croc = create_hero("excel_r309", 1)
        self.ally = create_hero("excel_r023", 1)
        self.enemy = create_hero("excel_r023", 2)
        self.battle.add_unit(self.ally, Position(3, 4))
        self.battle.add_unit(self.croc, Position(4, 4))
        self.battle.add_unit(self.enemy, Position(9, 4))
        self.battle.configure_turn_order([self.croc.unit_id, self.ally.unit_id, self.enemy.unit_id])
        self.battle.start_battle()

    def check_views(self, *, enemy_text="", ally_text="", fields=()):
        for view in self.battle.to_public_dict(), battle_observer_snapshot(self.battle):
            self.assertEqual([f["name"] for f in view["field_effects"]], list(fields))
            units = {u["id"]: u for u in view["units"]}
            for actor, expected in ((self.croc, ""), (self.ally, ally_text), (self.enemy, enemy_text)):
                unit = units[actor.unit_id]
                details = [s["description"] for s in unit.get("status_effects", [])
                           if s["name"] == "巨鳄近身边界"]
                self.assertEqual(details, [expected] if expected else [])
                legacy = [s if isinstance(s, str) else s["description"] for s in unit["statuses"]]
                if expected:
                    self.assertIn(expected, legacy)
                else:
                    self.assertFalse(any("巨鳄之怒" in s or "回避" in s for s in legacy))

    def test_entry_and_removal_are_silent_but_real_fields_are_visible(self):
        self.assertFalse(self.croc.has_status("巨鳄之怒"))
        self.check_views()
        field = BattleFieldEffect("测试场地")
        self.battle.add_field_effect(field)
        self.check_views(fields=(field.name,))
        self.battle.remove_field_effect(field)
        self.battle.remove_unit(self.croc)
        self.assertFalse(any("场地效果【巨鳄近身】" in line for line in self.battle.logs))
        self.assertIn("场地效果【测试场地】生效。", self.battle.logs)
        self.assertIn("场地效果【测试场地】结束。", self.battle.logs)
        self.assertFalse(self.enemy.has_status("巨鳄近身边界"))

    def test_live_range_and_rage_are_distinct(self):
        def move_targets():
            return self.battle.action_snapshot_for(self.enemy, player_visible_ids=set(self.battle.units))["move_targets"]

        evade = "仍可使用回避，但不会位移。"
        rage = "「巨鳄之怒」期间不能移出鳄鱼周围。"
        self.enemy.position = Position(6, 4)
        self.check_views(enemy_text=evade)
        self.assertIn(Position(7, 4).to_dict(), move_targets())
        self.enemy.position = Position(7, 4)
        self.check_views()
        self.enemy.position = Position(6, 4)
        self.battle.perform_action(dict(type="skill", unit_id=self.croc.unit_id, skill_code="crocodile_rage"))
        self.check_views(enemy_text=evade + rage, ally_text=rage)
        self.assertNotIn(Position(7, 4).to_dict(), move_targets())
        self.assertIn(Position(6, 5).to_dict(), move_targets())
