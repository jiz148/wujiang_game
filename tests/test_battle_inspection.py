"""Public battle details use the current unit and the current reaction window."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, Position, QueuedAction, ReactionWindow, StatusEffect
from wujiang.tactical.heroes.registry import create_hero, list_heroes
from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer


class BattleInspectionTests(unittest.TestCase):
    def test_numbering_matches_printed_card_even_when_components_span_rows(self):
        from wujiang.tactical.heroes.excel_roster_data import EXCEL_HERO_SPECS
        catalog = {h["code"]: h for h in list_heroes(with_trait_sources=True)}
        battle = Battle(width=10, height=10)
        # Check the published cards against the source fragments, not another
        # rendering of the mutable list. No battle simulation is required.
        for spec in EXCEL_HERO_SPECS:
            code = spec["code"]
            if code in catalog:
                printed = [row["fragment"] for row in spec["trait_fragments"]]
                self.assertEqual(catalog[code]["trait_sources"][:len(printed)], printed, code)
        for code in ("excel_r146", "fire_funeral", "excel_r065", "excel_r101", "excel_r120",
                     "excel_r306", "excel_r338", "excel_r373", "excel_r374", "dragon_rider", "elite_soldier"):
            with self.subTest(code=code):
                unit = create_hero(code, 1)
                data = unit.to_public_dict(battle)
                sources = data["trait_sources"]
                self.assertEqual(catalog[code]["trait_sources"], sources)
                for trait, published in zip(unit.traits, data["traits"], strict=True):
                    numbers = published.get("trait_numbers", [published["trait_number"]])
                    self.assertEqual(trait.display_label(), "特性" + "、".join(map(str, numbers)))
                    self.assertEqual("；".join(sources[n - 1] for n in numbers),
                                     trait.original_text() or trait.description)
        self.assertEqual(catalog["excel_r101"]["trait_sources"][3], "最高受到2格伤害")
        self.assertEqual(catalog["excel_r120"]["trait_sources"][5], "普攻被回避后攻击次数重置")
        self.assertEqual(catalog["excel_r306"]["trait_sources"][3], "可穿人")
        self.assertEqual(create_hero("excel_r306", 1).traits[0].display_numbers(), (1, 2, 3, 5, 6))
        self.assertEqual(create_hero("elite_soldier", 1).traits[0].display_label(), "特性2")
        self.assertEqual(create_hero("dragon_rider", 1).traits[1].display_label(), "特性1")

    def test_number_references_do_not_shift_when_earlier_traits_leave_or_return(self):
        battle = Battle(width=10, height=10)
        for code, number, phrase in (
            ("excel_r280", 2, "召唤一个“残影”"),
            ("excel_r318", 2, "本回合速+1"),
            ("excel_r363", 2, "每个己方回合结束时血-1/4"),
            ("excel_r161", 3, "不费魔使用2次远程龙息"),
        ):
            with self.subTest(code=code):
                unit = create_hero(code, 1)
                before = unit.public_trait_sources()
                self.assertIn(phrase, before[number - 1])
                trait = next(t for t in unit.traits if t.display_number() == number)
                first = unit.traits.pop(0)
                data = unit.to_public_dict(battle)
                self.assertEqual(data["trait_sources"], ["", *before[1:]])
                self.assertEqual(trait.display_label(), f"特性{number}")
                unit.traits.append(first)
                self.assertEqual(unit.public_trait_sources(), before)
                self.assertEqual(trait.display_label(), f"特性{number}")

    def test_granted_flight_gets_a_new_row_without_renaming_existing_traits(self):
        from wujiang.tactical.heroes.common import FlyingTrait
        unit = create_hero("excel_r146", 1)
        battle = Battle(width=10, height=10)
        before = unit.to_public_dict(battle)["traits"]
        unit.traits.append(FlyingTrait().bind(unit))
        after = unit.to_public_dict(battle)["traits"]
        self.assertEqual(after[:2], before)
        self.assertEqual(after[2]["source_text"], "飞行")
        self.assertEqual(unit.traits[2].display_label(), "特性3")

    def test_exact_trait_fragment_and_additional_trait(self):
        unit = create_hero("excel_r179", 1)
        data = unit.to_public_dict(Battle(width=8, height=8))
        traits = {trait["name"]: trait for trait in data["traits"]}
        self.assertEqual(traits["枪左两格普攻"]["source_fragment"], "攻2格")
        guard = traits["枪左同族掩护"]
        self.assertEqual(guard["source_fragment"], unit.raw_trait_text.split("；", 1)[1])
        self.assertNotEqual(guard["source_fragment"], guard["description"])
        # This additional trait implements the weather clause in the same
        # fragment. It has no independent original text.
        self.assertNotIn("source_fragment", traits["霞城枪士"])
        self.assertTrue(traits["霞城枪士"]["description"])

    def test_common_bare_title_keeps_its_effect_description(self):
        unit = create_hero("excel_r020", 1)
        data = unit.to_public_dict(Battle(width=8, height=8))
        flight = next(row for row in data["traits"] if row["name"] == "飞行")
        self.assertEqual(flight["source_fragment"], "飞行")
        self.assertIn("移动", flight["description"])

    def test_dual_timing_is_separate_from_primary_skill_timing(self):
        unit = create_hero("excel_r179", 1)
        data = unit.to_public_dict(Battle(width=8, height=8))
        skills = {skill["name"]: skill for skill in data["skills"]}
        dance = skills["收枪舞步"]
        self.assertEqual((dance["timing"], dance["reaction_timing"]), ("active", "passive"))
        self.assertIn("可以作为被动技能使用", dance["source_fragment"])
        for name in ("回避", "神速"):
            self.assertNotIn("reaction_timing", skills[name])

    def test_current_hit_uses_checked_targets_even_when_empty(self):
        battle = Battle(width=8, height=8)
        action = QueuedAction("skill_effect", "caster", "命中", 1, {}, target_unit_ids=["a", "b"])
        window = ReactionWindow(2, action, ["a"], {})
        for checked, expected in [(None, ["a", "b"]), (("b",), ["b"]), ((), [])]:
            with self.subTest(checked=checked):
                action.immediate_reaction_recipient_ids = checked
                queued = window.to_public_dict(battle)["queued_action"]
                self.assertEqual(queued["target_unit_ids"], ["a", "b"])
                self.assertEqual(queued["reaction_target_unit_ids"], expected)
                self.assertIsNot(queued["reaction_target_unit_ids"], action.target_unit_ids)
                self.assertNotIn("reaction_target_unit_ids", action.to_public_dict())

    def test_viewer_cannot_see_hidden_recipient_in_current_hit(self):
        battle = Battle(width=8, height=8)
        actor = create_hero("ellie", 1)
        visible = create_hero("elite_soldier", 2)
        hidden = create_hero("dark_human", 2)
        for x, unit in enumerate([actor, visible, hidden], 2):
            battle.add_unit(unit, Position(x, 3))
        battle.configure_turn_order([actor.unit_id, visible.unit_id, hidden.unit_id])
        battle.start_current_turn()
        hidden.add_status(StatusEffect("隐身"))
        recipients = (visible.unit_id, hidden.unit_id)
        action = QueuedAction("skill_effect", actor.unit_id, "范围", 1, {},
                              immediate_reaction_recipient_ids=recipients)
        battle.pending_chain = ReactionWindow(2, action, [visible.unit_id], {visible.unit_id: []})
        for viewer in (1, None, 2):
            state = battle_state_for_viewer(battle, viewer)
            queued = state["pending_chain"]["queued_action"]
            expected = list(recipients) if viewer == 2 else [visible.unit_id]
            self.assertEqual(queued["reaction_target_unit_ids"], expected)
        self.assertEqual(action.immediate_reaction_recipient_ids, recipients)


if __name__ == "__main__":
    unittest.main()
