"""Shared full-board 烈日 weather rules for fire-themed heroes."""

from __future__ import annotations

from wujiang.tactical.engine.core import Battle, DamageContext, Unit
from wujiang.tactical.heroes.mechanics.racial_weather import (
    SimpleGlobalWeatherEffect, WeatherUltimateSkill,
)
from wujiang.tactical.heroes.mechanics.water_weather import _hero_family_attribute
from wujiang.tactical.heroes.mechanics.weather_benefit import (
    accepts_favorable_weather, ignores_adverse_weather,
)


class SunnyWeatherEffect(SimpleGlobalWeatherEffect):
    weather_name = "烈日"

    def __init__(self, *, duration: int | None = 3) -> None:
        super().__init__(self.weather_name, duration=duration, marker="烈")
        self.description = (
            "全场烈日：速≥2的单位速−1；炎属性武将及原召唤链普攻/技能威力+1，"
            "水属性武将及原召唤链普攻/技能威力−1。"
        )

    def _covers(self, battle: Battle, unit: Unit) -> bool:
        return (unit.alive and unit.position is not None and not unit.banished
                and battle.weather_effect_applies(self, unit))

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        value = super().modify_unit_stat(battle, unit, stat_name, value)
        if (stat_name == "speed" and value >= 2 and self._covers(battle, unit)
                and not ignores_adverse_weather(battle, unit, self.weather_name)):
            return value - 1
        return value

    def on_after_damage_modifiers(self, battle: Battle, ctx: DamageContext) -> None:
        super().on_after_damage_modifiers(battle, ctx)
        source = ctx.source
        if (source is None or ctx.cancelled or ctx.raw_damage is not None
                or ctx.attack_power <= 0):
            return
        if not (ctx.is_skill or (not ctx.is_skill and ctx.tags & {"attack", "counter"})):
            return
        ctx.attack_power = max(0.0, ctx.attack_power + self.attack_power_delta(battle, source))

    def attack_power_delta(self, battle: Battle, source: Unit) -> int:
        if not self._covers(battle, source):
            return 0
        if (_hero_family_attribute(battle, source, "火")
                or accepts_favorable_weather(battle, source, self.weather_name)):
            return 1
        if (_hero_family_attribute(battle, source, "水")
                and not ignores_adverse_weather(battle, source, self.weather_name)):
            return -1
        return 0


class SkyFireSkill(WeatherUltimateSkill):
    ai_weather_action_slots = 3

    def __init__(self) -> None:
        super().__init__("sky_fire", "天火", weather_name="烈日", duration=3, marker="烈")

    def execute(self, battle: Battle, actor: Unit, payload: dict) -> None:
        battle.add_field_effect(SunnyWeatherEffect(duration=3), source=actor)

    def ai_priority_score(self, context) -> float:
        return context.shared.weather_cast_score(context)
