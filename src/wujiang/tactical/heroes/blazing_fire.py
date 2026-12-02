"""R173 E。暴热之火：烈日、冲击与可穿越技能位移的漩涡地形。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position,
    QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.hot_blood_trident import FlameChargeSkill
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.sunny_weather import SunnyWeatherEffect


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _is_fire_attribute(unit: Unit) -> bool:
    return unit.attribute in {"火", "炎"}


class BlazeBreathSkill(RemoteDragonBreathSkill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "blaze_breath"
        self.name = "爆炎"
        self.description = "远程龙息。"

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.can_use(battle, actor)[0]:
            return []
        ranked: list[tuple[float, dict[str, Any]]] = []
        for cells in self.patterns(battle, actor):
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(cells)}
            value = self.ai_payload_value(battle, actor, payload)
            if value > 0:
                ranked.append((value, payload))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in ranked[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any, patterns: list) -> str | None:
        return "no_profitable_blaze_area" if not self.ai_candidate_payloads(context) else None

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        base_power = actor.stat("attack")
        sunny_bonus = sum(field.attack_power_delta(battle, actor)
                          for field in battle.field_effects if isinstance(field, SunnyWeatherEffect))
        score = -18.0
        for unit in battle.effect_units_at_cells(cells, ignore=actor):
            if unit.magic_immunity:
                continue
            if unit.total_shields() > 0:
                value = 22.0
            else:
                power = base_power + max(
                    0, battle.unit_hit_count_for_cells(unit, cells) - 1)
                if power > 0:
                    power = max(0.0, power + sunny_bonus)
                value = min(unit.current_hp, battle.damage_rule.calculate_damage(
                    power, unit.stat("defense"))) * (125.0 if not unit.is_summon else 65.0)
            score += value if unit.player_id != actor.player_id else -1.5 * value
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: Any = None,
                                  shared: Any = None, action: Any = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class BlazingChargeSkill(FlameChargeSkill):
    resolves_from_current_position = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "blazing_charge"
        self.name = "烈炎冲击"
        self.description = "每3本人轮一次；攻击所选方向前5格，尽量移动到第6格，随后重置天火。"
        self.mana_cost = 0
        self.cooldown_turns = 3

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        sky_fire = actor.get_skill("sky_fire")
        if sky_fire is not None:
            sky_fire.uses_this_battle = 0
            sky_fire.cooldown_remaining = 0
            battle.log_public_event(f"{actor.name} 的烈炎冲击重置天火。", source=actor)


def _resolve_vortex_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("vortex_target_id") or ""))
    area = {Position(**cell) for cell in queued.payload.get("vortex_area", [])}
    if not _present(target) or _is_fire_attribute(target):
        return
    if not any(cell in area for cell in battle.unit_cells(target)):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"),
        is_skill=True, from_field_effect=True, action_name="火焰漩涡",
        tags={"skill", "fire_vortex", "fire"},
    ))


class FireVortexField(BattleFieldEffect):
    """Twenty boundary cells obstruct ordinary steps; all 36 cells can burn."""

    is_terrain = True

    def __init__(self, source_id: str, area: list[Position]) -> None:
        super().__init__(
            "火焰漩涡",
            "完整6×6区域；边界视为地形，内部非炎单位在本人轮末受施术者当前攻伤害。",
            duration=2,
        )
        self.source_id = source_id
        self.area = frozenset(area)
        left = min(cell.x for cell in area)
        right = max(cell.x for cell in area)
        top = min(cell.y for cell in area)
        bottom = max(cell.y for cell in area)
        self.boundary = frozenset(
            cell for cell in area
            if cell.x in {left, right} or cell.y in {top, bottom}
        )

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self.boundary, key=lambda cell: (cell.y, cell.x))

    def board_marker(self, battle: Battle) -> str:
        return "焰"

    def blocks_normal_terrain_step(
        self, battle: Battle, unit: Unit, start: Position, end: Position,
    ) -> bool:
        return bool(self.boundary.intersection(
            battle.unit_cells_at(unit, start) + battle.unit_cells_at(unit, end)))

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_id)
        if source is not None:
            for unit in battle.current_turn_bundle_units():
                if (_present(unit) and not _is_fire_attribute(unit)
                        and any(cell in self.area for cell in battle.unit_cells(unit))):
                    battle.queue_skill_effect_action(
                        actor=source, display_name="火焰漩涡", effect_code="fire_vortex",
                        payload={"vortex_target_id": unit.unit_id,
                                 "vortex_area": positions_to_dict(list(self.area)),
                                 "after_death_effect": True},
                        target_units=[unit], include_cell_units=False,
                        hostile=unit.player_id != source.player_id,
                        effect_resolver=_resolve_vortex_damage,
                    )
        super().on_any_turn_end(battle, ended_player_id)


class FireVortexSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__(
            "fire_vortex", "火焰漩涡",
            "每3本人轮一次；范3内选完整6×6，边界地形持续2轮，非炎单位在本人轮末受当前攻伤害。",
            cooldown_turns=3, target_mode="cell",
        )

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(battle, actor, 6, 6) if len(cells) == 36]

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "范内没有完整6×6漩涡落区。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择完整合法的6×6漩涡区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update(target_unit_ids=[], secondary_cells=[], requires_target=True)
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.can_use(battle, actor)[0]:
            return []
        ranked: list[tuple[float, dict[str, Any]]] = []
        for cells in self.patterns(battle, actor):
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(cells)}
            score = self.ai_payload_value(battle, actor, payload)
            if score > 0:
                ranked.append((score, payload))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in ranked[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any, patterns: list) -> str | None:
        return "no_profitable_vortex_area" if not self.ai_candidate_payloads(context) else None

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        score = -18.0
        for unit in battle.effect_units_at_cells(cells):
            if _is_fire_attribute(unit):
                continue
            value = 54.0 if not unit.is_summon else 30.0
            score += value if unit.player_id != actor.player_id else -1.5 * value
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        area = self.chosen_cells(battle, actor, payload)
        for field in list(battle.field_effects):
            if isinstance(field, FireVortexField) and field.source_id == actor.unit_id:
                battle.remove_field_effect(field)
        battle.add_field_effect(FireVortexField(actor.unit_id, area), source=actor)


class SunnyManaTrait(Trait):
    def __init__(self) -> None:
        super().__init__("烈日回魔", "身在烈日天气时每本人轮初自然回魔1。")

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and battle.unit_in_weather("烈日", owner):
            gained = owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{owner.name} 在烈日中自然回魔 {gained}。", source=owner)
