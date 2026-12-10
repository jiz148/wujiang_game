"""Shared Frost weather rule for the ice dragon and Yeti champions."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, Skill, Unit
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.mechanics.weather_benefit import accepts_favorable_weather, ignores_adverse_weather


def ice_lineage(battle: Battle, unit: Unit) -> bool:
    visited = set()
    ancestor = unit
    while ancestor.is_summon and ancestor.unit_id not in visited:
        visited.add(ancestor.unit_id)
        parent_id = ancestor.summoner_id or ancestor.mount_owner_id
        parent = battle.units.get(parent_id)
        if parent is None and parent_id:
            parent = next((old for old in battle.destroyed_units if old.unit_id == parent_id), None)
        if parent is None:
            break
        ancestor = parent
    return ancestor.attribute == "冰"


class FrostWeatherEffect(SimpleGlobalWeatherEffect):
    weather_name = "寒霜"

    def __init__(self, duration: int | None = None) -> None:
        super().__init__(self.weather_name, duration=duration, marker="霜")
        self.description = "寒霜：非冰武将及其召唤链速-1；施技付费前魔费+1。"

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if (stat_name == "speed" and battle.weather_effect_applies(self, unit)
                and not unit.direct_effects_blocked()
                and not ice_lineage(battle, unit)
                and not ignores_adverse_weather(battle, unit, self.weather_name)):
            return value - 1
        return value

    def modify_skill_mana_cost(self, battle: Battle, actor: Unit, skill: Skill,
                               payload: dict[str, Any] | None, cost: float) -> float:
        if (battle.weather_effect_applies(self, actor)
                and not actor.direct_effects_blocked()
                and not ice_lineage(battle, actor)
                and not ignores_adverse_weather(battle, actor, self.weather_name)):
            return cost + 1
        return cost

    def merge_into_existing(self, battle: Battle, existing_effects: list[Any]) -> bool:
        for effect in existing_effects:
            if battle.canonical_weather_name(getattr(effect, "weather_name", "")) != self.weather_name:
                continue
            if effect.duration is not None:
                effect.duration = None if self.duration is None else max(effect.duration, self.duration)
            battle.log_public_event("天气【寒霜】刷新。")
            return True
        return False
