"""Small public-state contracts, without a server, persistence service or AI match."""
from __future__ import annotations

import pickle
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from wujiang.tactical.engine.core import Battle, Position, QueuedAction, StatusEffect
from wujiang.tactical.engine.status_presentation import public_unit_status_effects
from wujiang.tactical.heroes.common import FlagStatus, GreatHolyLightField, MagicImmunityStatus, StatModifierStatus
from wujiang.tactical.heroes.registry import create_hero


class StatusProvenanceTests(unittest.TestCase):
    def fixture(self, left="excel_r262", right="excel_r147", *, distance=2):
        battle = Battle(width=12, height=12)
        actor, target = create_hero(left, 1), create_hero(right, 2)
        battle.add_unit(actor, Position(3, 4))
        battle.add_unit(target, Position(3 + distance, 4))
        battle.configure_turn_order([actor.unit_id, target.unit_id])
        battle.start_current_turn()
        return battle, actor, target

    def cast(self, battle, actor, code, **payload):
        battle.perform_action(dict(type="skill", skill_code=code, unit_id=actor.unit_id, **payload))
        for _ in range(8):
            if battle.pending_chain is None:
                return
            battle.perform_action({"type": "chain_skip"})
        self.fail("Chain did not resolve")

    def row(self, battle, unit, name):
        data = unit.to_public_dict(battle)
        self.assertEqual(data["status_effects"], public_unit_status_effects(unit, battle))
        selected = [row for row in data["status_effects"] if row["name"] == name]
        self.assertEqual(len(selected), 1, data["status_effects"])
        return selected[0]

    def test_drill_reports_only_effective_immunities(self):
        from wujiang.tactical.heroes.commander_knight import MeleeWarfareWeather
        from wujiang.tactical.heroes.overlaid_mecha_king import MagneticStormStatus

        battle, rat, enemy = self.fixture(left="excel_r043")
        self.cast(battle, rat, "drill_underground")
        row = self.row(battle, rat, "钢钻甲潜伏")
        self.assertEqual(set(row["flags"]), {"magic_immunity", "physical_immunity"})
        self.assertEqual(row["source_skill"], "钻地")
        self.assertIn("无敌 2 轮", row["description"])
        self.assertIn("不能普通移动", row["description"])

        weather = MeleeWarfareWeather(enemy.unit_id)
        battle.add_field_effect(weather, source=enemy)
        row = self.row(battle, rat, "钢钻甲潜伏")
        self.assertEqual(row["flags"], ["magic_immunity"])
        self.assertNotIn("无敌", row["description"])
        self.assertIn("仅魔法免疫", row["description"])
        battle.remove_field_effect(weather)
        rat.add_status(MagneticStormStatus(), source=enemy)
        row = self.row(battle, rat, "钢钻甲潜伏")
        self.assertEqual(row["flags"], ["physical_immunity"])
        self.assertIn("仅物理免疫", row["description"])

    def test_fan_preserves_original_text_and_ticks_only_at_owner_end(self):
        battle, bird, target = self.fixture()
        fan = bird.get_skill("great_feather_fan")
        cells = next(group for group in fan.patterns(battle, bird) if target.position in group)
        self.cast(battle, bird, fan.code, cells=[cell.to_dict() for cell in cells])
        row = self.row(battle, target, "大羽毛扇封技")
        self.assertEqual(row["source"], f"{bird.name} · 大羽毛扇")
        self.assertEqual(row["source_unit_id"], bird.unit_id)
        self.assertEqual(row["source_text"], fan.source_fragment or fan.description)
        self.assertEqual(row["flags"], ["active_skill_lock"])
        self.assertEqual((row["duration"], row["tick_scope"]), (2, "owner_turn_end"))
        self.assertIn("自己的第 2 个回合结束", row["duration_text"])
        battle.perform_action({"type": "end_turn"})
        actions = {a["code"]: a for a in battle.action_snapshot_for(target)["actions"]}
        self.assertIn("大羽毛扇", actions["god_form"]["disabled_reason"])
        self.assertEqual(self.row(battle, target, "大羽毛扇封技")["duration"], 2)
        self.assertIn("自己的下个回合结束", self.row(battle, target, "大羽毛扇封技")["duration_text"])
        battle.perform_action({"type": "end_turn"})
        self.assertEqual(self.row(battle, target, "大羽毛扇封技")["duration"], 1)

    def test_spear_reports_both_locks_once_and_drops_them_when_expired(self):
        battle, actor, target = self.fixture("excel_r230")
        target.base_stats.defense = 4
        target.current_hp = target.max_health = 10
        self.cast(battle, actor, "seahorse_spear", target_unit_id=target.unit_id)
        row = self.row(battle, target, "海神刺封移")
        self.assertEqual(row["source_skill"], "海神刺")
        self.assertEqual(row["flags"], ["cannot_move", "movement_skill_lock"])
        self.assertEqual(row["duration"], 1)
        self.assertIn("自己的下个回合结束", row["duration_text"])
        self.assertEqual(sum("cannot_move" in r["flags"] for r in public_unit_status_effects(target, battle)), 1)
        battle.perform_action({"type": "end_turn"})
        self.assertIn("本回合结束", self.row(battle, target, "海神刺封移")["duration_text"])
        actions = {a["code"]: a for a in battle.action_snapshot_for(target)["actions"]}
        for code in ("move", "piercing_strike"):
            self.assertIn("海神刺", actions[code]["disabled_reason"])
        battle.perform_action({"type": "end_turn"})
        self.assertFalse(target.cannot_move)
        self.assertFalse(any("cannot_move" in r["flags"] for r in public_unit_status_effects(target, battle)))

    def test_messenger_passive_is_not_credited_to_adjacent_skill_user(self):
        battle, caster, owner = self.fixture(right="excel_r150", distance=1)
        passive = next(t for t in owner.traits if t.name == "近魔防御")
        skill = caster.get_skill("great_feather_fan")
        battle.resolving_action = QueuedAction("skill", caster.unit_id, skill.name, 1, {"skill_code": skill.code})
        for _ in range(2):
            passive.on_skill_mana_paid(battle, caster, skill, 1)
        battle.resolving_action = None
        row = self.row(battle, owner, "近魔防御")
        self.assertEqual(row["source_kind"], "trait")
        self.assertEqual(row["source"], f"{owner.name} · 特性4")
        self.assertEqual(row["source_text"], owner.raw_trait_text.split("；")[-1])
        self.assertEqual(row["source_unit_id"], owner.unit_id)
        self.assertNotIn("source_skill", row)
        self.assertEqual(row["count"], 2)
        self.assertIn("下一敌方回合结束", row["duration_text"])
        self.assertEqual(len([s for s in owner.statuses if s.name == row["name"]]), 2)
        battle.turn_number += 1
        for status in list(owner.statuses):
            status.on_any_turn_end(battle, caster.player_id)
        self.assertFalse(owner.has_status(row["name"]))

    def test_god_form_updates_mobility_during_descend(self):
        battle, god, _ = self.fixture("excel_r147", "bard", distance=4)
        self.cast(battle, god, "god_form")
        row = self.row(battle, god, "神化")
        self.assertEqual(row["flags"], ["cannot_normal_move", "movement_skill_lock"])
        self.assertEqual(row["source_skill"], "神化")
        self.assertNotIn("duration", row)
        actions = {a["code"]: a for a in battle.action_snapshot_for(god)["actions"]}
        self.assertIn("神化", actions["move"]["disabled_reason"])
        self.assertIn("神化", actions["shensu"]["disabled_reason"])
        self.cast(battle, god, "god_descend")
        row = self.row(battle, god, "神化")
        self.assertFalse(row["flags"])
        self.assertNotIn("不能普通移动", row["description"])
        self.assertEqual(self.row(battle, god, "降临")["duration"], 1)
        self.assertTrue(battle.action_snapshot_for(god)["can_move"])

    def test_public_counters_and_immunities_do_not_duplicate_or_add_fictitious_sources(self):
        battle, _, unit = self.fixture()
        unit.shields, unit.protection_shields, unit.temporary_shields, unit.dodge_charges = 3, 1, 2, 2
        unit.add_status(MagicImmunityStatus())
        unit.add_status(FlagStatus("行动限制", "cannot_attack", duration=1, tick_scope="any_turn_end"))
        rows = public_unit_status_effects(unit, battle)
        self.assertEqual(sum("magic_immunity" in row["flags"] for row in rows), 1)
        self.assertEqual(self.row(battle, unit, "魔免（来自洗礼）")["tick_scope"], "owner_turn_start")
        self.assertIn("自己的下个回合开始", self.row(battle, unit, "魔免（来自洗礼）")["duration_text"])
        self.assertEqual(self.row(battle, unit, "行动限制")["tick_scope"], "any_turn_end")
        shield = self.row(battle, unit, "护盾")
        self.assertIn("5 层", shield["description"])
        self.assertIn("2 层", shield["description"])
        self.assertEqual(shield["source"], "")
        self.assertIn("2 次", self.row(battle, unit, "回避")["description"])
        battle.expire_chain_temporary_statuses()
        self.assertIn("3 层", self.row(battle, unit, "护盾")["description"])
        unit.clear_end_of_turn_shields()
        self.assertFalse(any("total_shields" in row["flags"] for row in public_unit_status_effects(unit, battle)))
        unit.temporary_shields = 2
        self.assertIn("连锁结束", self.row(battle, unit, "护盾")["duration_text"])

    def test_generic_source_persistence_legacy_and_distinct_timers(self):
        battle, actor, target = self.fixture()
        skill = actor.get_skill("great_feather_fan")
        battle.resolving_action = QueuedAction("skill", actor.unit_id, skill.name, 1, {"skill_code": skill.code})
        target.add_status(StatusEffect("新状态", duration=2), source=actor)
        target.add_status(StatusEffect("新状态", duration=1), source=actor)
        battle.resolving_action = None
        old = StatusEffect("旧状态")
        old.source_player_id = actor.player_id
        target.statuses.append(old.bind(target))
        before = public_unit_status_effects(target, battle)
        self.assertEqual([r["duration"] for r in before if r["name"] == "新状态"], [2, 1])
        self.assertNotEqual(before[0]["status_id"], before[1]["status_id"])
        self.assertEqual(before[0]["source_skill"], skill.name)
        self.assertFalse(hasattr(target.statuses[0], "source_unit_id"))
        self.assertEqual(self.row(battle, target, old.name)["source"], "")
        restored = pickle.loads(pickle.dumps(battle))
        self.assertEqual(before, public_unit_status_effects(restored.units[target.unit_id], restored))

    def test_common_shensu_displays_real_description_when_original_is_only_a_title(self):
        battle, actor, _ = self.fixture()
        skill = actor.get_skill("shensu")
        skill.source_fragment = "￥ 神速【1】"
        self.cast(battle, actor, skill.code)
        effect = self.row(battle, actor, "神速")
        self.assertEqual(effect["source_skill"], "神速")
        self.assertEqual(effect["source_text"], skill.description)
        self.assertEqual(effect["source_unit_id"], actor.unit_id)

    def test_preexisting_source_id_is_distinct_from_soft_persimmon_fallback(self):
        battle, actor, target = self.fixture()
        battle.special_mode_codes = ("soft_persimmon",)
        battle.resolving_action = QueuedAction("attack", actor.unit_id, "普攻", 1, {})
        sourced, ambiguous = StatusEffect("已指定"), StatusEffect("未指定")
        sourced.source_unit_id = actor.unit_id
        target.add_status(sourced)
        target.add_status(ambiguous)
        battle.resolving_action = None
        self.assertEqual(ambiguous.source_unit_id, actor.unit_id)
        self.assertEqual(self.row(battle, target, sourced.name)["source_unit_id"], actor.unit_id)
        self.assertEqual(self.row(battle, target, ambiguous.name)["source"], "")

    def test_no_hidden_or_suppressed_identity_even_after_caster_reappears(self):
        battle, actor, target = self.fixture()
        skill = actor.get_skill("great_feather_fan")

        def apply(name):
            target.add_status(StatusEffect(name), source=actor, source_component=skill)

        def check(name):
            row = self.row(battle, target, name)
            self.assertEqual(row["source_kind"], "unknown")
            self.assertFalse(row["source"])
            self.assertFalse({"source_unit_id", "source_unit_name", "source_skill", "source_text"}.intersection(row))

        apply("已知来源")
        actor.add_status(StatusEffect("隐身"))
        check("已知来源")
        apply("隐身时生效")
        actor.remove_status(actor.get_status("隐身"), battle)
        check("隐身时生效")
        with battle.suppress_logs():
            apply("隐藏结算")
        check("隐藏结算")
        actor.banished = True
        check("已知来源")
        actor.banished, actor.position = False, None
        check("已知来源")

    def test_trait_aura_field_and_unnamed_stat_delta_have_verified_sources(self):
        from wujiang.tactical.heroes.mechanics.alexander import AlexanderMagicAuraTrait
        from wujiang.tactical.heroes.mechanics.avalanche import BigAvalancheWeatherEffect

        battle, actor, _ = self.fixture()
        ally = create_hero("bard", actor.player_id)
        battle.add_unit(ally, Position(3, 5))
        aura = AlexanderMagicAuraTrait().bind(actor)
        actor.traits.append(aura)
        self.assertEqual(self.row(battle, ally, "魔法免疫")["source_unit_id"], actor.unit_id)
        actor.add_status(StatusEffect("隐身"))
        self.assertFalse(self.row(battle, ally, "魔法免疫")["source"])
        actor.remove_status(actor.get_status("隐身"), battle)
        field = GreatHolyLightField(actor.unit_id)
        battle.add_field_effect(field)
        ally.add_status(StatModifierStatus("增益", speed_delta=1), source_component=field)
        row = self.row(battle, ally, "增益")
        self.assertEqual(row["source_kind"], "field")
        self.assertEqual(row["source"], f"{actor.name} · 大圣光")
        self.assertIn("速度 +1", row["description"])
        battle.add_field_effect(BigAvalancheWeatherEffect())
        weather = self.row(battle, ally, "不能移动")
        self.assertEqual(weather["source_kind"], "field")
        self.assertEqual(weather["source"], "大雪崩")
        self.assertNotIn("source_unit_id", weather)

    def test_clone_view_never_discloses_which_body_cast_a_shared_effect(self):
        from wujiang.tactical.heroes.mechanics.clone_split import CloneHealthLinkStatus
        from wujiang.tactical.rooms.autochess import battle_observer_snapshot
        from wujiang.tactical.rooms.multiplayer import battle_state_for_viewer

        battle, actor, target = self.fixture()
        target.add_status(StatusEffect("受影响"), source=actor)
        clone = create_hero("excel_r262", actor.player_id)
        clone.is_clone = clone.is_summon = True
        clone.summoner_id = actor.unit_id
        battle.add_unit(clone, Position(3, 6))
        link = CloneHealthLinkStatus()
        actor.statuses.append(link.bind(actor))
        view = battle_state_for_viewer(battle, target.player_id)
        data = next(item for item in view["units"] if item["id"] == target.unit_id)
        self.assertNotIn("source_unit_id", data["status_effects"][0])
        for unit in view["units"]:
            for key in ("status_effects", "statuses"):
                self.assertFalse(any(row["name"] == link.name for row in unit[key]))
        observer = battle_observer_snapshot(battle)
        source = next(item for item in observer["units"] if item["id"] == actor.unit_id)
        self.assertNotIn(link.description, source["statuses"])
        self.assertNotIn(link.name, [row["name"] for row in source.get("status_effects", [])])
        self.assertIn(link, actor.statuses)
