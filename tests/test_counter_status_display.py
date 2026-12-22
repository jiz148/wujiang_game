"""The counter shown to a player comes from public state, not effect duration."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, Position, StatusEffect
from wujiang.tactical.engine.counter_status_display import counter_status_display
from wujiang.tactical.heroes.crimson_savior_r231 import DragonFireCounter
from wujiang.tactical.heroes.electronic_ogre import OgreShieldNetwork
from wujiang.tactical.heroes.garcia_servant import GarciaServantMark
from wujiang.tactical.heroes.hope_emperor_r175 import HopeLightningMark
from wujiang.tactical.heroes.hot_blood_trident import TridentPursuitMark
from wujiang.tactical.heroes.ice_eye_rosita import IceEyeCounter
from wujiang.tactical.heroes.lava_valley_rider import LavaPoint
from wujiang.tactical.heroes.lonely_fireworks import LonelyFireworkCounter
from wujiang.tactical.heroes.mechanics.erasure_apostle import ErasureCounterStatus
from wujiang.tactical.heroes.mechanics.iaido import PerfectDeflectStatus
from wujiang.tactical.heroes.mechanics.mountain_god import MountainGodCounterStatus
from wujiang.tactical.heroes.mechanics.natsume import WindWallCounterStatus
from wujiang.tactical.heroes.mechanics.oil_counter import OilCounter
from wujiang.tactical.heroes.mechanics.tianyuan import TianyuanCounterStatus
from wujiang.tactical.heroes.nameless_rock_soldier import RockGrowthStatus
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.sand_king_r297 import SandKingCounterPoint
from wujiang.tactical.heroes.snake_king import SnakeCounterStatus, VenomCounterStatus
from wujiang.tactical.heroes.special_force_abyss import AbyssPursuitSlow
from wujiang.tactical.heroes.special_force_energy import add_energy, spend_energy
from wujiang.tactical.heroes.yeti_niyam import NiyamMarkers


class CounterStatusDisplayTests(unittest.TestCase):
    def test_declared_counters_reach_both_boards(self):
        from wujiang.tactical.heroes.excel_roster_data import EXCEL_HERO_SPECS
        from wujiang.tactical.heroes.registry import HERO_REGISTRY
        from wujiang.tactical.rooms.autochess import battle_observer_snapshot

        # Build the inventory from actual public values, not a second list of labels.
        def read(battle, unit):
            bp = unit.to_public_dict(battle)["status_effects"]
            frame = next(u for u in battle_observer_snapshot(battle)["units"] if u["id"] == unit.unit_id)
            points = [r["counter"] for r in bp if "counter" in r]
            self.assertEqual(points, [r["counter"] for r in frame.get("status_effects", []) if "counter" in r])
            return {p["name"]: p["value"] for p in points}

        battle = Battle(width=10, height=10)
        target, source = create_hero("elite_soldier", 1), create_hero("bard", 2)
        battle.add_unit(target, Position(2, 2))
        battle.add_unit(source, Position(4, 2))
        origin = source.unit_id
        cases = [SnakeCounterStatus(), VenomCounterStatus(), ErasureCounterStatus(origin),
                 LavaPoint(origin, origin, 3), GarciaServantMark(origin), WindWallCounterStatus(),
                 SandKingCounterPoint(origin), MountainGodCounterStatus(), LonelyFireworkCounter(),
                 HopeLightningMark(), DragonFireCounter(), IceEyeCounter(), OilCounter(2),
                 TianyuanCounterStatus(3), OgreShieldNetwork(), NiyamMarkers(2)]
        for effect in cases:
            target.add_status(effect, source=source)
        add_energy(target, 4)
        points = read(battle, target)
        self.assertTrue({effect.name for effect in cases} <= points.keys())
        self.assertEqual(points["新能源计数点"], 4)
        for code in ("168", "298", "307", "370", "371", "372"):
            other = Battle(width=10, height=10)
            owner = create_hero("excel_r" + code, 1)
            other.add_unit(owner, Position(2, 2))
            points.update(read(other, owner))

        # A new name in the roster must get a real display case above.
        raw = {s["code"]: s["raw_skill_text"] + s["raw_trait_text"] for s in EXCEL_HERO_SPECS}
        for code, hero in HERO_REGISTRY.items():
            if not code.startswith(("excel_", "strategy_")):
                raw[code] = hero.raw_skill_text + hero.raw_trait_text
        for code, text in raw.items():
            text = text.replace("记数点", "计数点").replace("毒舌计数点", "毒蛇计数点").replace("毒蛇”计数点", "毒蛇计数点")
            if code == "erasure_apostle":
                text = text.replace("被去掉计数点单位造成计数点", "")
            for name in points:
                text = text.replace(name.replace("记数点", "计数点"), "")
            if code in {"excel_r315", "excel_r319"}:
                text = text.replace("能源计数点", "")  # shorthand for 新能源
            self.assertNotRegex(text, "计数点|指示物", code)

    def test_trials_balance_only_exists_after_activation_and_counts_down(self):
        from wujiang.tactical.rooms.autochess import battle_observer_snapshot
        battle = Battle(width=10, height=10)
        actor, other = create_hero("excel_r038", 1), create_hero("elite_soldier", 2)
        battle.add_unit(actor, Position(2, 2))
        battle.add_unit(other, Position(7, 7))
        battle.configure_turn_order([actor.unit_id, other.unit_id])
        battle.start_current_turn()

        def balance(data):
            return [(r["counter"]["value"], r["counter"]["limit"])
                    for r in data.get("status_effects", []) if r["name"] == "剩余复活次数"]

        self.assertEqual(balance(actor.to_public_dict(battle)), [])
        battle.perform_action(dict(type="skill", unit_id=actor.unit_id, skill_code="twelve_trials"))
        for left in range(11, -1, -1):
            if left < 11:
                actor.alive = False
                actor.current_hp = 0
                battle.cleanup_dead_units()
            frame = next(u for u in battle_observer_snapshot(battle)["units"] if u["id"] == actor.unit_id)
            self.assertEqual(balance(frame), [(left, 11)])
            self.assertEqual(balance(actor.to_public_dict(battle)), [(left, 11)])

    def test_last_spend_leaves_one_personal_balance(self):
        for code, factory in (("035", MountainGodCounterStatus), ("175", HopeLightningMark),
                              ("227", OgreShieldNetwork), ("277", lambda: TianyuanCounterStatus(4)),
                              ("299", LonelyFireworkCounter), ("386", lambda: NiyamMarkers(3))):
            with self.subTest(code=code):
                battle = Battle(width=10, height=10)
                actor = create_hero("excel_r" + code, 1)
                battle.add_unit(actor, Position(2, 2))
                status = factory()
                def values():
                    return [r["counter"]["value"] for r in actor.to_public_dict(battle)["status_effects"]
                            if r["name"] == status.name]
                self.assertEqual(values(), [0])
                actor.add_status(status, source=actor)
                self.assertEqual(values(), [counter_status_display(status)["value"]])
                actor.remove_status(status, battle)
                self.assertEqual(values(), [0])

    def test_invisible_sources_do_not_create_impossible_combined_cap(self):
        battle = Battle(width=10, height=10)
        target = create_hero("elite_soldier", 1)
        battle.add_unit(target, Position(2, 2))
        for x in (3, 4):
            source = create_hero("bard", 2)
            battle.add_unit(source, Position(x, 2))
            mark = TridentPursuitMark(source, 1)
            mark.count = 2
            target.add_status(mark, source=source)
            source.banished = True
        row, = (r for r in target.to_public_dict(battle)["status_effects"] if r["name"] == "杏村追击记号")
        self.assertEqual(row["counter"]["value"], 4)
        self.assertNotIn("limit", row["counter"])
        self.assertNotIn("source_unit_id", row)

    def test_reads_live_quantity_not_trigger_or_duration(self):
        for status, field, value, label in (
            (IceEyeCounter(), "points", 9, "冰眼"),
            (OilCounter(), "points", 7, "泼油"),
            (DragonFireCounter(), "points", 3, "龙火"),
            (TianyuanCounterStatus(1), "points", 11, "叹号"),
            (OgreShieldNetwork(), "count", 0, "电子"),
            (RockGrowthStatus(), "stacks", 2, "巨大"),
            (PerfectDeflectStatus(4), "charges", 3, "挡开"),
        ):
            with self.subTest(name=status.name):
                setattr(status, field, value)
                row = counter_status_display(status)
                self.assertEqual((row["name"], row["short"], row["value"]), (status.name, label, value))
                self.assertTrue(row["description"])
                self.assertNotIn("limit", row)
        self.assertEqual(counter_status_display(NiyamMarkers(2))["limit"], 3)

    def test_energy_capacity_is_owner_specific_and_zero_survives_spending(self):
        actor = create_hero("excel_r314", 1)
        self.assertEqual(add_energy(actor, 10), 6)
        status = actor.get_status("新能源计数点")
        self.assertEqual(counter_status_display(status)["limit"], 6)
        self.assertTrue(spend_energy(actor, 6))
        self.assertEqual(counter_status_display(status)["value"], 0)
        target = create_hero("elite_soldier", 2)
        self.assertEqual(add_energy(target, 10), 10)
        free = counter_status_display(target.get_status("新能源计数点"))
        self.assertEqual(free["value"], 10)
        self.assertNotIn("limit", free)

    def test_separate_mark_sources_and_distinct_snake_effects(self):
        battle = Battle(width=10, height=10)
        actor, other, target = (create_hero("bard", 1), create_hero("elite_soldier", 1),
                                create_hero("excel_r175", 2))
        for x, unit in enumerate((actor, other, target)):
            battle.add_unit(unit, Position(x + 1, 3))
        for source in (actor, actor, other):
            target.add_status(ErasureCounterStatus(source.unit_id))
        for status in [SnakeCounterStatus(), VenomCounterStatus(), VenomCounterStatus(),
                       *(HopeLightningMark() for _ in range(6))]:
            target.add_status(status)

        rows = target.to_public_dict(battle)["status_effects"]
        sources = {row["source_unit_id"]: row["counter"]["value"] for row in rows if row["name"] == "抹杀计数点"}
        self.assertEqual(sources, {actor.unit_id: 2, other.unit_id: 1})
        counters = {row["name"]: row["counter"] for row in rows if "counter" in row}
        self.assertEqual(counters["毒蛇计数点"]["value"], 1)
        self.assertEqual(counters["剧毒计数点"]["value"], 2)
        self.assertEqual(counters["电光计数点"]["value"], 6)
        self.assertNotIn("limit", counters["电光计数点"])

    def test_chess_frame_keeps_exact_values_after_live_balance_changes(self):
        from wujiang.tactical.rooms.autochess import battle_observer_snapshot

        battle = Battle(width=10, height=10)
        actor = create_hero("excel_r314", 1)
        battle.add_unit(actor, Position(3, 4))
        battle.add_unit(create_hero("elite_soldier", 2), Position(4, 4))
        add_energy(actor, 2)
        actor.add_status(OilCounter(4))
        actor.add_status(VenomCounterStatus())
        actor.add_status(VenomCounterStatus())

        frame = next(row for row in battle_observer_snapshot(battle)["units"] if row["id"] == actor.unit_id)
        live_rows = actor.to_public_dict(battle)["status_effects"]
        self.assertEqual(frame["status_effects"], live_rows)
        self.assertTrue(spend_energy(actor, 1))
        counters = {row["name"]: row["counter"]["value"] for row in frame["status_effects"] if "counter" in row}
        self.assertEqual(counters, {"新能源计数点": 2, "泼油计数点": 4, "剧毒计数点": 2})

    def test_trait_and_skill_banks_preserve_zero_and_real_caps(self):
        for code, label, field, limit in (
            ("excel_r168", "奥义计数点", "arcana_points", None),
            ("excel_r298", "窃习者计数点", "count", None),
            ("excel_r307", "傀儡计数点", "points", None),
            ("excel_r370", "灰烬计数点", "points", 3),
            ("excel_r371", "大地计数点", "points", 6),
            ("excel_r372", "太虚计数点", "points", 2),
            ("excel_r050", "复仇层数", "revenge_count", None),
        ):
            with self.subTest(code=code):
                battle = Battle(width=10, height=10)
                actor = create_hero(code, 1)
                battle.add_unit(actor, Position(3, 3))
                component = next(part for part in [*actor.traits, *actor.skills] if hasattr(part, field))
                for value in (0, 2):
                    setattr(component, field, value)
                    rows = actor.to_public_dict(battle)["status_effects"]
                    point = next(row["counter"] for row in rows if row["name"] == label)
                    self.assertEqual(point["value"], value)
                    self.assertEqual(point.get("limit"), limit)
                component.hidden = True
                self.assertNotIn(label, [row["name"] for row in actor.to_public_dict(battle)["status_effects"]])

    def test_no_private_fields_or_guessed_counters(self):
        private = ErasureCounterStatus("not-public")
        self.assertNotIn("not-public", repr(counter_status_display(private)))
        private.hidden = True
        self.assertIsNone(counter_status_display(private))
        pursuit = AbyssPursuitSlow()
        pursuit.stacks_by_source = {"secret-a": 3, "secret-b": 2}
        row = counter_status_display(pursuit)
        self.assertEqual(row["value"], 5)
        self.assertNotIn("secret", repr(row))
        unrelated = StatusEffect("技能冷却", duration=3)
        unrelated.count = 42
        self.assertIsNone(counter_status_display(unrelated))
        self.assertIsNone(counter_status_display(StatusEffect("冰眼计数点", duration=5)))


if __name__ == "__main__":
    unittest.main()
