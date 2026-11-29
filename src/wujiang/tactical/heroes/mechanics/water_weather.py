"""Local sea and rain weather, shared by water-themed heroes."""

from __future__ import annotations

from wujiang.tactical.engine.core import Battle, BattleFieldEffect, DamageContext, Position, Unit
from wujiang.tactical.engine.army import is_army_soldier
from wujiang.tactical.heroes.mechanics.weather_benefit import accepts_favorable_weather


def _hero_family_attribute(battle: Battle, unit: Unit, attribute: str) -> bool:
    """A summoned unit inherits weather eligibility from its original hero chain."""
    visited: set[str] = set()
    current: Unit | None = unit
    while current is not None and current.unit_id not in visited:
        visited.add(current.unit_id)
        if current.is_clone or is_army_soldier(current):
            return False
        if not current.is_summon:
            return current.attribute in ({"火", "炎"} if attribute == "火" else {attribute})
        current = battle.units.get(str(current.summoner_id or ""))
    return False


def water_weather_applies(effect: BattleFieldEffect, battle: Battle, unit: Unit) -> bool:
    return bool(getattr(effect, "weather_name", "") in {"大海", "暴雨"}
                and unit.alive and unit.position is not None and not unit.banished
                and battle.weather_effect_applies(effect, unit))


def water_weather_stat(effect: BattleFieldEffect, battle: Battle, unit: Unit,
                       stat_name: str, value: float) -> float:
    if stat_name != "speed" or not water_weather_applies(effect, battle, unit):
        return value
    if effect.weather_name == "暴雨":
        return value + 1
    return value + 1 if (_hero_family_attribute(battle, unit, "水")
                         or accepts_favorable_weather(battle, unit, effect.weather_name)) else value


def water_weather_pass_through(effect: BattleFieldEffect, battle: Battle, unit: Unit) -> bool:
    return (getattr(effect, "weather_name", "") == "大海"
            and water_weather_applies(effect, battle, unit)
            and (_hero_family_attribute(battle, unit, "水")
                 or accepts_favorable_weather(battle, unit, effect.weather_name))
            and not unit.innate_traits_suppressed())


def water_weather_power(effect: BattleFieldEffect, battle: Battle, ctx: DamageContext) -> None:
    source = ctx.source
    if (source is None or ctx.cancelled or ctx.raw_damage is not None
            or not water_weather_applies(effect, battle, source)):
        return
    if ctx.weather_base_attack_power is None:
        ctx.weather_base_attack_power = ctx.attack_power
    if ctx.weather_base_attack_power <= 0:
        return
    attack = not ctx.is_skill and bool(ctx.tags & {"attack", "counter"})
    if not (attack or ctx.is_skill):
        return
    if effect.weather_name == "大海":
        if (_hero_family_attribute(battle, source, "水")
                or accepts_favorable_weather(battle, source, effect.weather_name)):
            ctx.attack_power += 1
        elif ctx.is_skill and ctx.weather_base_attack_power >= 1:
            ctx.attack_power = max(0.0, ctx.attack_power - 1)
        return
    if (_hero_family_attribute(battle, source, "水")
            or accepts_favorable_weather(battle, source, effect.weather_name)):
        ctx.attack_power += 1
    elif attack and _hero_family_attribute(battle, source, "火"):
        ctx.attack_power = max(0.0, ctx.attack_power - 1)
    elif ctx.is_skill and ("火" in ctx.action_name or "炎" in ctx.action_name
                           or bool(ctx.tags & {"fire", "flame"})):
        ctx.attack_power = max(0.0, ctx.attack_power - 1)


class WaterWeatherField(BattleFieldEffect):
    """A fixed visible region with dynamic recipient checks and one named contribution."""

    def __init__(self, weather_name: str, cells: list[Position], *, duration: int | None) -> None:
        if weather_name not in {"大海", "暴雨"}:
            raise ValueError(weather_name)
        super().__init__(weather_name, f"局部{weather_name}天气；单位进入和离开时动态生效。", duration=duration)
        self.weather_name = weather_name
        self.cells = tuple(cells)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "海" if self.weather_name == "大海" else "雨"

    def applies(self, battle: Battle, unit: Unit) -> bool:
        return water_weather_applies(self, battle, unit)

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        return water_weather_stat(self, battle, unit, stat_name, value)

    def grants_pass_through_to(self, battle: Battle, unit: Unit) -> bool:
        return water_weather_pass_through(self, battle, unit)

    def on_after_damage_modifiers(self, battle: Battle, ctx: DamageContext) -> None:
        water_weather_power(self, battle, ctx)
