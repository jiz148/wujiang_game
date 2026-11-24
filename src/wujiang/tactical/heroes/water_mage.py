"""R272 Water Mage: selected local sea and directional rain weather."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import (
    MagicWallSkill, match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill
from wujiang.tactical.heroes.mechanics.electric_wind import front_rectangle_patterns
from wujiang.tactical.heroes.mechanics.foundation import NaturalRecoveryTrait
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.water_weather import WaterWeatherField, _hero_family_attribute


class WaterWallSkill(MagicWallSkill):
    """Jinchi confirmed water wall is a name-only variant of magic wall."""

    def __init__(self) -> None:
        super().__init__()
        self.code = "water_wall"
        self.name = "水墙"
        self.description = "同魔墙：被动连锁，每名受影响友军费1魔并获得本连锁临时1盾。"

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("水墙只能通过连锁使用。")


class WaterMageWaveSkill(RemoteDragonBreathSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_area_bonus_codes = frozenset({"water_wave_cannon"})

    def __init__(self) -> None:
        super().__init__()
        self.code = "water_wave_cannon"
        self.name = "水波炮"
        self.description = "远程龙吸：费2魔、每本人轮最多2次，范内选2×2区域造成技能伤。"

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -25.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            if target.magic_immunity or target.total_shields():
                damage = 0.0
            value += damage * (115.0 if target.player_id != actor.player_id else -135.0)
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class WaterMageWeatherSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    weather_name: str

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_weather_cells")
        return cached or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        patterns = self.patterns(battle, actor)
        if not patterns:
            return False, "没有合法的天气区域。"
        if payload and "cells" in payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_weather_cells": positions_to_dict(self.chosen_cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = set(self.chosen_cells(battle, actor, payload))
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -10.0 if self.mana_cost_for_payload(battle, actor, payload) == 0 else -24.0
        for unit in battle.all_units():
            if not unit.alive or unit.position is None or unit.banished:
                continue
            if not any(cell in cells for cell in battle.unit_cells(unit)):
                continue
            if battle.unit_in_weather(self.weather_name, unit):
                continue
            water = _hero_family_attribute(battle, unit, "水")
            fire = _hero_family_attribute(battle, unit, "火")
            gain = (64.0 if water else 20.0) if self.weather_name == "大海" else (
                46.0 if water else -22.0 if fire else 8.0)
            value += gain if unit.player_id == actor.player_id else -gain
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class WaterHomeSkill(WaterMageWeatherSkill):
    weather_name = "大海"

    def __init__(self) -> None:
        super().__init__("water_home", "水魔法。家乡",
                         "每本人轮首次免费、之后每次1魔；范3选5×5局部大海，持续5轮。",
                         mana_cost=1, target_mode="cell")

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self.uses_this_turn == 0 else 1.0

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [pattern for pattern in remote_rectangle_patterns(battle, actor, 5, 5)
                if len(pattern) == 25]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_uses_remaining"] = int(self.uses_this_turn == 0)
        return result

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        battle.add_field_effect(WaterWeatherField("大海", cells, duration=5), source=actor)
        battle.log_public_event(f"{actor.name} 在5×5区域制造大海天气。", source=actor)


class AzureGemSkill(WaterMageWeatherSkill):
    weather_name = "暴雨"

    def __init__(self) -> None:
        super().__init__("azure_gem", "碧蓝宝石",
                         "大招：本战一次，选择身前方向形成宽3格至棋盘边缘的暴雨区域。",
                         max_uses_per_battle=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return front_rectangle_patterns(battle, actor, depth=max(battle.width, battle.height), width=3)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        battle.add_field_effect(WaterWeatherField("暴雨", cells, duration=None), source=actor)
        battle.log_public_event(f"{actor.name} 的碧蓝宝石在前方展开暴雨。", source=actor)


class WaterMageSeaRecovery(NaturalRecoveryTrait):
    def __init__(self) -> None:
        super().__init__()
        self.name = "海中自然回复"
        self.description = "仅在大海天气中，本人轮初自然回血1/4并回魔1。"

    def on_owner_turn_start(self, battle: Battle) -> None:
        if self.owner is not None and battle.unit_in_weather("大海", self.owner):
            super().on_owner_turn_start(battle)
