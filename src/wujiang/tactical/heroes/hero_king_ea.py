"""R097 EA: a declared area permanently disappears next owner turn."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, Position, QueuedAction, Skill, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, pattern_signature,
    positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def _resolve_ea_erasure(battle: Battle, actor: Unit, action: QueuedAction) -> None:
    field = next((effect for effect in battle.field_effects
                  if isinstance(effect, HeroKingEAField)
                  and effect.component_id == action.payload.get("ea_field_id")), None)
    if field is not None and not field.active:
        field.activate(battle, actor)


class HeroKingEAField(BattleFieldEffect):
    """Keep the missing cells and erased bodies out of later interactions."""

    def __init__(self, source_id: str, cells: list[Position]) -> None:
        super().__init__("EA消失区域", "没有伤害；下个施术者本人回合开始时，该区域及其中单位永久消失。")
        self.source_unit_id = source_id
        self.cells = tuple(cells)
        self.active = False

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "空" if self.active else "EA"

    def allows_unit_position(self, battle: Battle, unit: Unit,
                             position: Position) -> bool:
        return not self.active or not set(battle.unit_cells_at(unit, position)).intersection(self.cells)

    def blocks_forced_movement(self, battle: Battle, position: Position) -> bool:
        return self.active and position in self.cells

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if self.active or active_unit is None or active_unit.unit_id != self.source_unit_id:
            return
        battle.queue_skill_effect_action(
            actor=active_unit, display_name="EA区域消失", effect_code="ea_erasure",
            payload={"ea_field_id": self.component_id, "ignore_shield": True, "ignore_magic_immunity": True,
                     "refresh_cell_targets": True},
            target_units=self.occupants(battle), target_cells=list(self.cells),
            include_cell_units=False, effect_resolver=_resolve_ea_erasure,
        )

    def occupants(self, battle: Battle) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit.alive and not unit.banished and unit.position is not None
                and set(battle.unit_cells(unit)).intersection(self.cells)]

    def activate(self, battle: Battle, actor: Unit) -> None:
        self.active = True
        battle.blocked_cells.update((cell.x, cell.y) for cell in self.cells)
        battle.log_public_event("EA区域永久消失，范围内单位彻底离开战场。",
                                source=actor)
        battle.erase_units_permanently(self.occupants(battle), source=actor)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_unit_id and not self.active:
            battle.remove_field_effect(self)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["active"] = self.active
        return data


class HeroKingEASkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("hero_king_ea", "EA",
                         "本场一次；没有伤害；选6×6区域，下个本人回合开始时区域永久消失，其中单位被破坏且不可复活。",
                         max_uses_per_battle=1, target_mode="cell")

    def directly_damages_on_use(self) -> bool:
        return False

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        patterns = remote_rectangle_patterns(battle, actor, 6, 6)
        seen = set()
        result = []
        for cells in patterns:
            key = pattern_signature(cells)
            if key not in seen:
                seen.add(key)
                result.append(cells)
        return result

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择当前范内起的合法6×6区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update({"target_unit_ids": [], "secondary_cells": [],
                        "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_ea_cells": positions_to_dict(self.chosen_cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = []
        seen = set()
        for cells in self.patterns(battle, actor):
            recipients = tuple(sorted(unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                      if unit.alive and not unit.banished))
            if recipients in seen:
                continue
            seen.add(recipients)
            candidates.append({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code, "cells": positions_to_dict(cells)})
        return sorted(candidates, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:18]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = 0.0
        for unit in battle.effect_units_at_cells(cells):
            if not unit.alive or unit.banished:
                continue
            if unit.player_id != actor.player_id and not battle.unit_can_be_selected(unit, actor=actor)[0]:
                continue
            weight = 35.0 + unit.level * 7.0
            value += weight if unit.player_id != actor.player_id else -weight * 1.8
        return value - 20.0 if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_ea_cells")
                 if "declared_ea_cells" in payload else self.chosen_cells(battle, actor, payload))
        battle.add_field_effect(HeroKingEAField(actor.unit_id, cells), source=actor)
        battle.log_public_event(f"{actor.name} 声明EA区域；下个本人回合开始时消失。", source=actor)
