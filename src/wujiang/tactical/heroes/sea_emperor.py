"""R176 海皇。古空棘鱼: sea summons and global sea control."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Position, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.mechanics.sunny_weather import SunnyWeatherEffect
from wujiang.tactical.heroes.mechanics.water_weather import water_weather_power
from wujiang.tactical.heroes.water_mage import WaterMageWaveSkill


class SeaSpineFish(AbstractHero):
    hero_code = "sea_spine_fish"
    hero_name = "海刺鱼"
    role = "召唤物"
    attribute = "水"
    race = "鱼人"
    level = 1
    base_stats = Stats(attack=3, defense=4, speed=4, attack_range=2, mana=0)
    raw_skill_text = ""
    raw_trait_text = ""

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


class SeaSpineFishSkill(SummonFollowerSkill):
    """A normal paid summon with an independent one-per-two-owner-turn free charge."""
    public_summon_type = SeaSpineFish

    def __init__(self) -> None:
        super().__init__()
        self.code = "sea_spine_fish"
        self.name = "海刺鱼"
        self.description = "外邻合法格召海刺鱼，通常费1魔；每两本人轮有一次免费召唤。"
        self.mana_cost = 1.0
        self.max_uses_per_turn = None
        self.free_wait = 0

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells

        body = set(battle.unit_cells(actor))
        probe = SeaSpineFish(actor.player_id)
        return sorted((cell for cell in set(square_around_cells(battle, body, 1)) - body
                       if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self.free_wait == 0 else super().mana_cost_for_payload(battle, actor, payload)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        super().on_any_turn_end(battle, ended_player_id)
        if self.free_wait and battle.unit_belongs_to_current_turn(self.owner):
            self.free_wait -= 1

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_uses_remaining"] = int(self.free_wait == 0)
        return result

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        base = super().ai_payload_value(battle, actor, payload)
        if base <= -1000:
            return base
        existing = sum(unit.hero_code == SeaSpineFish.hero_code and unit.summoner_id == actor.unit_id
                       and unit.alive and unit.position is not None
                       for unit in battle.player_units(actor.player_id))
        return base + (15.0 if self.free_wait == 0 else -8.0) - 33.0 * existing

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的海刺鱼落格已失效。", source=actor)
            return
        was_free = self.free_wait == 0
        child = SeaSpineFish(actor.player_id)
        battle.summon_unit(child, cell, summoner=actor)
        if was_free:
            self.free_wait = 2
        battle.log_public_event(f"{actor.name} {'免费' if was_free else '付费'}召唤海刺鱼。",
                                source=actor, target=child)


class SeaEmperorAreaDamageSkill(WaterMageWaveSkill):
    ai_area_shortlist_limit = 8

    @property
    def ai_select_legal_payloads(self):
        if self.owner is not None and self.owner.hero_code == "excel_r176":
            return self.shortlist_area_payloads
        return None

    def shortlist_area_payloads(self, battle: Battle, actor: Unit,
                                payloads: Iterable[dict[str, Any]], shared: Any,
                                is_legal: Callable[[dict[str, Any]], bool]) -> list[dict[str, Any]]:
        areas = list(payloads)
        if actor.hero_code != "excel_r176" or len(areas) <= self.ai_area_shortlist_limit:
            return [payload for payload in areas if is_legal(payload)]
        ranked = sorted(range(len(areas)), key=lambda index: self.ai_coarse_area_score(
            battle, actor, areas[index], shared), reverse=True)
        retained = []
        for index in ranked:
            if is_legal(areas[index]):
                retained.append(index)
                if len(retained) == self.ai_area_shortlist_limit:
                    break
        # Validate until the same top legal areas are found, then restore candidate order.
        return [areas[index] for index in sorted(retained)]

    def ai_coarse_area_score(self, battle: Battle, actor: Unit, payload: dict[str, Any], shared: Any) -> float:
        cells = shared.positions(payload["cells"])
        attribution = battle.units.get(str(payload.get("effect_source_unit_id") or ""), actor)
        attack = actor.stat("attack")
        pierce = self.ignores_shield_for_payload(battle, actor, payload)
        half_pierce = self.half_ignores_shield_for_payload(battle, actor, payload) or any(
            getattr(component, "all_damage_half_pierce", False) for component in actor.iter_components())
        powers = {}
        score = 0.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity or target.direct_effects_blocked():
                continue
            hostile = target.player_id != actor.player_id
            if target.total_shields() > 0 and not (pierce or half_pierce):
                impact = 20.0
            elif target.dodge_charges > 0:
                impact = 12.0
            else:
                hits = max(1, battle.unit_hit_count_for_cells(target, cells))
                if hits not in powers:
                    powers[hits] = self.coarse_weather_power(battle, attribution, attack + hits - 1)
                power = powers[hits]
                if pierce:
                    damage = target.damage_fraction_after_limits(
                        battle.damage_rule.calculate_damage(power, target.stat("defense")))
                else:
                    damage = shared.estimate_damage(battle, target, power, half_ignore_shield=half_pierce)
                impact = min(target.current_hp, damage) * 100.0
                if damage >= target.current_hp:
                    impact += 90.0
            score += impact if hostile else -1.3 * impact
        return score

    def coarse_weather_power(self, battle: Battle, source: Unit, power: float) -> float:
        # The mount can supply weather attribution, but the spell uses the
        # caster's attack. No damage settlement or generic hooks run here.
        context = DamageContext(source=source, target=source, attack_power=power, is_skill=True,
                                action_name=self.name, tags={"skill", self.code})
        for field in battle.field_effects:
            if getattr(field, "weather_name", "") in {"大海", "暴雨"}:
                water_weather_power(field, battle, context)
            elif isinstance(field, SunnyWeatherEffect) and context.attack_power > 0:
                context.attack_power = max(0.0, context.attack_power + field.attack_power_delta(battle, source))
        return context.attack_power

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_priority_score(self, context: Any) -> float:
        return context.r18_effect_score(self)


class SeaEmperorWaveSkill(SeaEmperorAreaDamageSkill):
    ai_area_bonus_codes = frozenset({"sea_emperor_wave"})

    def __init__(self) -> None:
        super().__init__()
        self.code = "sea_emperor_wave"
        self.description = "费2魔，每本人轮最多两次，按远程龙息在范内选2×2造成当前攻技能伤。"


class WaterDragonBombSkill(SeaEmperorAreaDamageSkill):
    ai_area_bonus_codes = frozenset({"water_dragon_bomb"})

    def __init__(self) -> None:
        super().__init__()
        self.code = "water_dragon_bomb"
        self.name = "水龙弹"
        self.description = "大招：本战一次，在范内选完整横向或纵向3×5区域，以当前攻造成普通技能伤。"
        self.mana_cost = 0.0
        self.max_uses_per_turn = None
        self.max_uses_per_battle = 1

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        candidates = remote_rectangle_patterns(battle, actor, 3, 5)
        candidates += remote_rectangle_patterns(battle, actor, 5, 3)
        unique: dict[frozenset[Position], list[Position]] = {}
        for pattern in candidates:
            if len(pattern) == 15:
                unique.setdefault(frozenset(pattern), pattern)
        return list(unique.values())


class AtlantisSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("atlantis", "亚特兰蒂斯",
                         "大招：本战一次，将全场天气变为大海，水属性原召唤链得增益，其他单位伤害技能减威。",
                         max_uses_per_battle=1, target_mode="self")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if any(getattr(effect, "global_weather", False) and getattr(effect, "weather_name", "") == "大海"
               and actor.player_id in getattr(effect, "weather_owner_player_ids", set())
               for effect in battle.field_effects):
            return -100.0
        from wujiang.tactical.heroes.mechanics.water_weather import _hero_family_attribute

        value = 8.0
        for unit in battle.all_units():
            if not unit.alive or unit.position is None or unit.banished or battle.unit_in_weather("大海", unit):
                continue
            gain = 42.0 if _hero_family_attribute(battle, unit, "水") else -17.0
            value += gain if unit.player_id == actor.player_id else -gain
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.add_field_effect(SimpleGlobalWeatherEffect("大海", marker="海"), source=actor)
        battle.log_public_event(f"{actor.name} 发动亚特兰蒂斯，全场天气变为大海。", source=actor)


class SeaEmperorFreeSkillTrait(Trait):
    def __init__(self) -> None:
        super().__init__("大海恩典", "本人仅受大海天气覆盖时，可在本人轮额外免费使用一次原本费魔的技能。")
        self.used_turn_number = -1

    def extra_turn_skill_use_available(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        if (actor is not self.owner or battle.current_turn_unit() is not actor
                or self.used_turn_number == battle.turn_number or skill.timing != "active" or skill.mana_cost <= 0
                or (isinstance(skill, SeaSpineFishSkill) and skill.free_wait == 0)):
            return False
        return battle.unit_in_weather("大海", actor) and not any(
            battle.canonical_weather_name(effect.weather_name) != "大海"
            and battle.weather_effect_applies(effect, actor)
            for effect in battle.field_effects if getattr(effect, "weather_name", None)
        )

    def consume_extra_turn_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        self.used_turn_number = battle.turn_number
        battle.log_public_event(f"{actor.name} 在大海中额外免费使用【{skill.name}】。", source=actor)
